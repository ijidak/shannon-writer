"""``shannon run --type persuasive --estimate``: the requests a run can make, worked out before it
starts (specification Section 9.3, Equations 1 to 4, Proposition 3; ADR 0033).

The figures are checked against the formulas of ``system-design/persuasive-writing/
worked-example.py`` at the specification's defaults. Nothing here calls a model: where a test
runs ``--estimate`` the models are FakeWriters that raise when called.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

import persuasive_run_fakes as pfakes
from shannon_writer.cli import main
from shannon_writer.config.settings import load_settings
from shannon_writer.models import FakeWriter
from shannon_writer.persuasive.estimate import (
    estimate,
    expected_segments,
    reader_expected,
    reader_most,
    writer_expected,
    writer_most,
)
from shannon_writer.persuasive.parameters import PersuasiveParameters
from shannon_writer.persuasive.run import run_persuasive
from shannon_writer.runner import assemble

WORKED_EXAMPLE = (
    Path(__file__).resolve().parents[1]
    / "system-design"
    / "persuasive-writing"
    / "worked-example.py"
)


@pytest.fixture(scope="module")
def spec_example():
    """The specification's own worked-example script, loaded as a module (its name has a hyphen)."""
    module_spec = importlib.util.spec_from_file_location("worked_example_spec", WORKED_EXAMPLE)
    assert module_spec is not None and module_spec.loader is not None
    module = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(module)
    return module


def example(tmp_path: Path, persuasive: str = "") -> Path:
    return pfakes.copy_example(tmp_path / "cast-iron", persuasive)


@pytest.fixture
def silent_models(monkeypatch):
    """``shannon run`` is given writers that raise when called, and a builder that records that it
    was asked to build them. ``--estimate`` must use neither."""
    writer, reader = FakeWriter(), FakeWriter()  # no replies and no default: any call raises
    built: list = []
    monkeypatch.setattr(assemble, "build_components", pfakes.factory(writer, reader, built))
    return writer, reader, built


# ====================================================================== the formulas


def test_the_defaults_give_the_specifications_outline_and_bounds(spec_example):
    defaults = PersuasiveParameters()
    # Section 2.3: n* = 8, alpha-hat = 0.4 gives 4.4, so a starting outline of 4.
    assert estimate(defaults, 25).outline == 4 == spec_example.outline_size(8, 0.4, 3, 25)
    # Proposition 3 with n_0 = 5: 18 + 26 + 3 = 47 Reader requests, 48 with the final verdict.
    # (n* = 9 sizes the outline at 5: 9 x 0.6 - 0.4 = 5.)
    five = estimate(PersuasiveParameters(length=9), 25)
    assert five.outline == 5
    assert five.reader_most == 47 == 18 + 26 + 3
    assert five.reader_most_with_final_verdict == 48
    # With n_0 = 4 an unattended run writes at most 24 body segments (Proposition 2).
    assert estimate(defaults, 25).most_segments == 24
    assert estimate(defaults, 25).reader_most == 46


def test_five_agreed_truths_at_the_defaults_make_at_most_47_reader_requests(spec_example):
    """The number worked-example.py prints for 'unattended run, n0 = 5'."""
    p = PersuasiveParameters()
    n_s, n_r, g, x_max = p.max_starts, p.max_rounds, p.answers_per_question, p.pause_every
    from_the_script = 2 * n_s * n_r + (5 + g * x_max + 1) + (2 + 1)  # the script's own line
    assert reader_most(p, 5) == from_the_script == 47


@pytest.mark.parametrize(
    ("accept_rate", "length", "total"), [(0.2, 6, 32), (0.4, 9, 39), (0.6, 13, 54)]
)
def test_the_expected_figures_are_the_specifications_section_9_3(
    spec_example, accept_rate, length, total
):
    segments = expected_segments(5, accept_rate)
    assert segments == pytest.approx(spec_example.expected_length(5, accept_rate))
    assert reader_expected(segments) == pytest.approx(spec_example.reader_requests(3, segments))
    assert writer_expected(segments) == pytest.approx(spec_example.writer_requests(3, segments))
    assert round(reader_expected(segments) + writer_expected(segments)) == total
    # The same through the estimate, with the length that gives a starting outline of 5.
    figures = estimate(PersuasiveParameters(length=length, accept_rate=accept_rate), 25)
    assert figures.outline == 5
    assert figures.reader_expected + figures.writer_expected == pytest.approx(
        reader_expected(segments) + writer_expected(segments)
    )


def test_the_expected_segments_are_equation_4():
    figures = estimate(PersuasiveParameters(), 25)
    assert figures.expected_segments == pytest.approx((4 + 0.4) / (1 - 0.4))
    assert figures.reader_expected == pytest.approx(3 + (figures.expected_segments + 1) + 2)
    assert figures.writer_expected == pytest.approx(3 + 2 * figures.expected_segments + 3)


def test_the_outline_never_exceeds_the_truths_the_project_has():
    figures = estimate(PersuasiveParameters(length=20), 6)
    assert figures.outline == 6
    assert figures.reader_most == figures.reader_most_largest  # no truth is left to add


def test_the_bounds_follow_the_limits():
    p = PersuasiveParameters(max_starts=1, max_rounds=2, pause_every=3, max_revisions=1, length=8)
    assert reader_most(p, 4) == 2 * 1 * 2 + (4 + 3 + 1) + (1 + 1)
    # The Writer: selection, negotiation (2 N_s N_r + N_s), title, segments, a ruling and a
    # rewrite at each of n_max + 1 consultations, conclusion, revisions and the gaps request.
    n_max = 4 + 3
    assert writer_most(p, 4) == 1 + (4 + 1) + 1 + n_max + 2 * (n_max + 1) + 1 + 1 + 1


def test_a_larger_project_can_agree_more_truths_than_the_outline_asks_for():
    figures = estimate(PersuasiveParameters(), 25)
    assert figures.reader_most_largest == reader_most(PersuasiveParameters(), 25)
    assert figures.writer_most_largest == writer_most(PersuasiveParameters(), 25)
    assert figures.reader_most_largest > figures.reader_most


# ====================================================================== the bounds hold


@pytest.mark.parametrize("questions", [0, 4])
def test_scripted_runs_stay_within_the_bounds_and_near_the_expected_figures(tmp_path, questions):
    """A scripted run makes no more requests than the bounds allow."""
    root = example(tmp_path, "pause_every = 3")
    ruled = [pfakes.accept(["T4"], "On induction"), pfakes.gap(), pfakes.reject(), pfakes.gap()]
    writer_script = pfakes.WriterScript(rulings=ruled[:questions])
    reader_script = pfakes.ReaderScript(
        questions=[f"Question number {i}?" for i in range(questions)]
    )
    result = run_persuasive(
        root,
        load_settings(project_dir=root),
        make_components=pfakes.factory(pfakes.writer(writer_script), pfakes.reader(reader_script)),
        seed=7,
    )
    assert result.outcome is not None
    parameters = PersuasiveParameters(pause_every=3)
    figures = estimate(parameters, 25)
    assert len(reader_script.asked) <= figures.reader_most_with_final_verdict
    assert len(writer_script.asked) <= figures.writer_most
    assert len(reader_script.asked) <= figures.reader_most_largest + 1
    assert len(writer_script.asked) <= figures.writer_most_largest


# ====================================================================== shannon run --estimate


def test_estimate_prints_the_figures_for_the_example_and_makes_no_request(
    tmp_path, capsys, silent_models
):
    root = example(tmp_path)
    code = main(["run", "--type", "persuasive", "--project", str(root), "--estimate"])
    out = capsys.readouterr().out
    assert code == 0, out
    writer, reader, built = silent_models
    assert writer.calls == [] and reader.calls == []  # no request to any model
    assert built == []  # the models were not even built
    # Nothing was run: no run folder, no article, no report.
    assert not (root / ".shannon").exists()
    assert not (root / "final.md").exists() and not (root / "report.md").exists()

    # The figures at the defaults on the 25-truth example project.
    assert "Starting outline: 4 of the project's 25 truths" in out
    assert "Expected body segments: 7.3, which is (4 + 0.4) / (1 - 0.4)" in out
    assert "Most body segments in an unattended run: 24" in out
    assert "At most, in an unattended run: 46, or 47 with the verdict on the final text" in out
    assert "18 to agree on a thesis and truths (2 x 3 attempts x 3 rounds)" in out
    assert "25 questions (4 + 1 x 20 + 1)" in out and "3 verdicts on the draft" in out
    assert "Expected, for one attempt at an agreement: about 13.3" in out
    assert "Expected, for one attempt at an agreement: about 20.7" in out
    assert "The specification gives no bound for the Writer" in out
    # The edit loop is said to add its own requests, with no number invented for it.
    assert "The edit loop and the final draft add requests of their own" in out
    assert "No figure is given for them" in out
    assert "estimates from a model, not measurements" in out
    assert "--estimate made no request to any model" in out


def test_estimate_with_five_truths_agreed_says_47_and_48(tmp_path, capsys, silent_models):
    root = example(tmp_path)
    assert main(["run", "--project", str(root), "--estimate", "--length", "9"]) == 0
    out = capsys.readouterr().out
    assert "Starting outline: 5 of the project's 25 truths" in out
    assert "At most, in an unattended run: 47, or 48 with the verdict on the final text" in out
    assert "26 questions (5 + 1 x 20 + 1)" in out
    assert "Expected body segments: 9.0" in out
    assert "about 15.0" in out and "about 24.0" in out  # 39 requests in all, as Section 9.3


def test_estimate_follows_the_projects_own_limits_and_the_run_options(
    tmp_path, capsys, silent_models
):
    root = example(tmp_path, "accept_rate = 0.6\nmax_starts = 1\npause_every = 5")
    assert main(["run", "--project", str(root), "--estimate", "--length", "13"]) == 0
    out = capsys.readouterr().out
    assert "Expected body segments: 14.0, which is (5 + 0.6) / (1 - 0.6)" in out
    assert "2 x 1 attempts x 3 rounds" in out and "5 + 1 x 5 + 1" in out


def test_estimate_names_the_models_from_the_settings(tmp_path, monkeypatch, capsys, silent_models):
    monkeypatch.setenv("SHANNON_WRITER_PRIMARY_PROVIDER", "anthropic")
    monkeypatch.setenv("SHANNON_WRITER_PRIMARY_MODEL", "the-writer-model")
    monkeypatch.setenv("SHANNON_WRITER_SECONDARY_PROVIDER", "google")
    monkeypatch.setenv("SHANNON_WRITER_SECONDARY_MODEL", "the-reader-model")
    monkeypatch.setenv("SHANNON_SCORER_PROVIDER", "cerebras")
    monkeypatch.setenv("SHANNON_SCORER_MODEL", "the-scoring-model")
    root = example(tmp_path)
    assert main(["run", "--project", str(root), "--estimate"]) == 0
    out = capsys.readouterr().out
    assert "Writer (writes the article): the-writer-model (anthropic)" in out
    assert "Reader (a simulated person who questions it): the-reader-model (google)" in out
    assert "Scoring model (the edit loop's): the-scoring-model (cerebras)" in out
    assert "One model plays both" not in out


def test_estimate_says_when_one_model_plays_both_roles(tmp_path, capsys, silent_models):
    root = example(tmp_path)
    assert main(["run", "--project", str(root), "--estimate"]) == 0
    assert "One model plays both the Writer and the Reader" in capsys.readouterr().out


def test_estimate_reports_an_incomplete_project_as_a_run_does(tmp_path, capsys, silent_models):
    empty = tmp_path / "empty"
    empty.mkdir()
    code = main(["run", "--type", "persuasive", "--project", str(empty), "--estimate"])
    estimate_out = capsys.readouterr().out
    assert code == 2
    assert (
        f"The project at {empty.resolve()} is not complete for --type persuasive:" in estimate_out
    )
    assert "truths.md: 0 truths found" in estimate_out
    assert "No estimate was made, and nothing was sent to any model." in estimate_out
    assert "Expected body segments" not in estimate_out

    # The same project, run for real, says the same lines about it.
    assert main(["run", "--type", "persuasive", "--project", str(empty)]) == 2
    run_out = capsys.readouterr().out
    said = [
        line
        for line in estimate_out.splitlines()
        if line.startswith(("The project at", "  truths.md", "  benefits.md", "  personas"))
    ]
    assert said and all(line in run_out.splitlines() for line in said)
    writer, reader, _ = silent_models
    assert writer.calls == [] and reader.calls == []


def test_estimate_reports_an_identifier_that_is_not_in_the_project(tmp_path, capsys, silent_models):
    root = example(tmp_path)
    assert main(["run", "--project", str(root), "--estimate", "--benefit", "B9"]) == 2
    out = capsys.readouterr().out
    assert "--benefit B9 is not in the project" in out and "B1, B2, B3" in out
    assert "Expected body segments" not in out


def test_estimate_says_an_attended_run_is_not_bounded(tmp_path, capsys, silent_models):
    root = example(tmp_path)
    assert main(["run", "--project", str(root), "--estimate", "--attended"]) == 0
    assert "an attended run is not bounded" in capsys.readouterr().out


def test_estimate_belongs_to_the_persuasive_type(tmp_path, capsys, silent_models):
    (tmp_path / "brief.toml").write_text("", encoding="utf-8")
    code = main(["run", "--type", "outlined", "--project", str(tmp_path), "--estimate"])
    assert code == 2
    assert "--estimate is an option of --type persuasive" in capsys.readouterr().out


def test_run_help_documents_estimate(capsys):
    with pytest.raises(SystemExit):
        main(["run", "--help"])
    out = capsys.readouterr().out
    assert "--estimate" in out and "exit without making any request" in " ".join(out.split())


# ====================================================================== at the start of a real run


def test_a_real_run_prints_the_same_estimate_before_it_starts(tmp_path, capsys, monkeypatch):
    writer_script = pfakes.WriterScript(rulings=[pfakes.accept(["T4"], "On induction")])
    reader_script = pfakes.ReaderScript(questions=["Will it work on my induction hob?"])
    monkeypatch.setattr(
        assemble,
        "build_components",
        pfakes.factory(pfakes.writer(writer_script), pfakes.reader(reader_script)),
    )
    root = example(tmp_path)
    assert main(["run", "--type", "persuasive", "--project", str(root)]) == 0
    out = capsys.readouterr().out
    assert "Starting outline: 4 of the project's 25 truths" in out
    assert "At most, in an unattended run: 46" in out
    # The estimate comes before the first line of the run itself.
    assert out.index("Starting outline:") < out.index("Negotiation, attempt 1")


def test_a_run_on_an_incomplete_project_prints_no_estimate(tmp_path, capsys, silent_models):
    empty = tmp_path / "empty"
    empty.mkdir()
    assert main(["run", "--type", "persuasive", "--project", str(empty)]) == 2
    out = capsys.readouterr().out
    assert "Starting outline" not in out and "is not complete for --type persuasive" in out
