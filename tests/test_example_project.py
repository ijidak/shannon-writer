"""The example project in examples/persuasive-cast-iron loads, is complete and holds what the
specification's worked example (Section 9.2) needs."""

from __future__ import annotations

import re
from pathlib import Path

from shannon_writer.cli import main
from shannon_writer.projects import Defaults, check_complete, load_project

EXAMPLE = Path(__file__).resolve().parent.parent / "examples" / "persuasive-cast-iron"


def snapshot(folder: Path) -> dict[str, bytes]:
    return {str(p.relative_to(folder)): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def test_the_example_project_is_complete_for_the_persuasive_type():
    content = load_project(EXAMPLE)
    assert content.problems == ()
    assert check_complete(content, "persuasive") == []
    assert content.type == "persuasive"
    assert content.name == "Brindlecast Ironware (made up)"


def test_it_sets_no_default_so_a_run_chooses_for_itself():
    content = load_project(EXAMPLE)
    assert content.defaults == Defaults()
    assert dict(content.persuasive) == {}


def test_it_has_twenty_to_thirty_truths_three_or_four_benefits_and_two_personas():
    content = load_project(EXAMPLE)
    assert 20 <= len(content.truths) <= 30
    assert 3 <= len(content.benefits) <= 4
    assert sorted(p.id for p in content.personas) == ["induction-cook", "weekend-searer"]
    for persona in content.personas:
        assert len(persona.soul_document.split()) >= 200, persona.id


def test_it_holds_the_six_truths_of_the_worked_example():
    truths = {t.id: t.statement.lower() for t in load_project(EXAMPLE).truths}
    assert "one piece" in truths["T1"] and "coating" in truths["T1"]
    assert "oil baked onto the iron" in truths["T2"] and "hour" in truths["T2"]
    assert "rust" in truths["T3"] and "seasoned again" in truths["T3"]
    assert "induction" in truths["T4"] and "oven" in truths["T4"]
    assert "guarantees" in truths["T5"] and "cracking" in truths["T5"]
    assert "nonstick coating wears" in truths["T7"] and "cannot be renewed" in truths["T7"]


def test_no_truth_answers_the_questions_the_worked_example_leaves_open():
    # Consultation 4 must be a gap (acidic food) and consultation 3 is beside the point (founder).
    for truth in load_project(EXAMPLE).truths:
        text = truth.statement.lower()
        assert not re.search(r"acid|tomato|vinegar|wine|citrus|lemon", text), truth.id
        assert not re.search(r"found(ed|er)|started the company", text), truth.id


def test_the_unsupported_benefit_is_the_one_about_fat():
    benefits = {b.id: b.statement for b in load_project(EXAMPLE).benefits}
    assert benefits["B3"] == "Cook without any fat."
    readme = (EXAMPLE / "README.md").read_text(encoding="utf-8")
    assert "B3: Cook without any fat.** **This is the benefit the truths cannot support." in readme


def test_the_check_command_exits_0_and_changes_nothing(capsys):
    before = snapshot(EXAMPLE)
    assert main(["project", "check", "--type", "persuasive", "--project", str(EXAMPLE)]) == 0
    assert "is complete for the type persuasive" in capsys.readouterr().out
    assert snapshot(EXAMPLE) == before
