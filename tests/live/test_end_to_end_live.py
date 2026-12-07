"""Live test: ``shannon run`` writes one short made-up piece from a brief, end to end.

Skipped unless ``SHANNON_LIVE_TESTS=1`` is set and there is a key for a writing model and for a
scoring model, so ``uv run pytest`` never reaches the network. The writer is Anthropic when
``ANTHROPIC_API_KEY`` is set (otherwise OpenRouter, then Google) and the scoring model is
Cerebras when ``CEREBRAS_API_KEY`` is set (otherwise OpenRouter, then Google), each with the
provider's default model from ``shannon_writer/config/defaults.py``.

The piece is about 250 words with two headings, on a made-up village's footbridge. The brief
leaves a few answers out, so the Planner completes it first. One run asks the writing model for
the completed brief, the outline, the draft, the stitched text and the humanized text (more if a
reply has to be asked for again), and the scoring model for each sentence and each pair of
paragraphs in each pass: a few cents in all.

The settings folder and the project folder are temporary; the real ``~/.config/shannon`` is
never read. Run with ``-s`` to see the progress, the final text and the report:

    SHANNON_LIVE_TESTS=1 uv run pytest tests/live/test_end_to_end_live.py -v -rs -s
"""

from __future__ import annotations

import os

import pytest

from shannon_writer.cli import main
from shannon_writer.core import Brief, BriefHeading, BriefKeyPoint
from shannon_writer.core.controller import RunRecord
from shannon_writer.core.record import Outcome

WRITERS = (
    ("anthropic", "ANTHROPIC_API_KEY"),
    ("openrouter", "OPENROUTER_API_KEY"),
    ("google", "GEMINI_API_KEY"),
)
SCORERS = (
    ("cerebras", "CEREBRAS_API_KEY"),
    ("openrouter", "OPENROUTER_API_KEY"),
    ("google", "GEMINI_API_KEY"),
)

TITLE = "Why Tarn Hollow repaints its footbridge every spring"
HEADINGS = ("What the paint protects", "Who does the work")

BRIEF = Brief(
    title=TITLE,
    form="short article for a village newsletter",
    target_length=250,
    overall_thought=(
        "Repainting the footbridge each spring is cheap upkeep that keeps the only dry path to "
        "the school open, and the village does it together."
    ),
    reader_goal="Understand why the bridge is repainted every year and how to help.",
    reader="People who live in the village of Tarn Hollow.",
    reader_knows="Where the footbridge is and that it is repainted each April.",
    headings=(
        BriefHeading(
            HEADINGS[0],
            (
                BriefKeyPoint("Winter damp rots unpainted larch planks within three years"),
                BriefKeyPoint("A closed bridge means a forty-minute walk round by the road"),
            ),
        ),
        BriefHeading(HEADINGS[1]),
    ),
    source_material=(
        "Made-up notes. Tarn Hollow is an invented village. Its footbridge over the Tarn beck "
        "is 14 metres long and made of larch planks on two steel beams. It is the only dry "
        "path from the east side of the village to the school; the road route takes forty "
        "minutes on foot. The planks rot within about three years if the paint fails, because "
        "the valley is damp all winter. The village repaints it on the second Saturday of "
        "April. About twenty volunteers turn up; the job takes one day. The parish council "
        "buys the paint, about 180 pounds a year. Replacing the planks would cost about 9,000 "
        "pounds. The school's oldest class paints the handrails. Volunteers should bring a "
        "brush and old clothes; lunch is provided at the village hall."
    ),
)


def _first_with_key(choices) -> str | None:
    return next((provider for provider, key in choices if os.environ.get(key)), None)


def test_live_end_to_end_run(tmp_path, monkeypatch, capsys):
    if os.environ.get("SHANNON_LIVE_TESTS") != "1":
        pytest.skip("live tests are off; set SHANNON_LIVE_TESTS=1 to run them")
    writer, scorer = _first_with_key(WRITERS), _first_with_key(SCORERS)
    if writer is None or scorer is None:
        pytest.skip("no key is set for a writing model and a scoring model")

    # Temporary settings and project folders, and no settings from the caller's environment.
    for name in list(os.environ):
        if name.startswith("SHANNON_"):
            monkeypatch.delenv(name)
    monkeypatch.setenv("SHANNON_CONFIG_DIR", str(tmp_path / "config"))
    monkeypatch.setenv("SHANNON_WRITER_PRIMARY_PROVIDER", writer)
    monkeypatch.setenv("SHANNON_SCORER_PROVIDER", scorer)
    project = tmp_path / "project"
    project.mkdir()
    BRIEF.save_toml(project / "brief.toml")
    monkeypatch.chdir(project)

    code = main(["run", "--yes"])

    progress = capsys.readouterr().out
    final_path, report_path = project / "final.md", project / "report.md"
    final = final_path.read_text(encoding="utf-8") if final_path.exists() else "(no final.md)"
    report = report_path.read_text(encoding="utf-8") if report_path.exists() else "(no report.md)"
    with capsys.disabled():
        print("\n==================== progress ====================")
        print(progress)
        print("==================== final.md ====================")
        print(final)
        print("==================== report.md ====================")
        print(report)
        print(f"==================== exit code {code} ====================")

    assert report_path.exists(), "no report was written"
    runs = sorted(p for p in (project / ".shannon" / "runs").iterdir() if (p / "run.json").exists())
    record = RunRecord.load(runs[-1])
    assert record.report is not None
    outcome, notes = record.report.outcome, "\n".join(record.report.notes)
    if outcome not in (Outcome.CONVERGED, Outcome.BOUNDED):
        pytest.fail(f"the run ended as {outcome.value}, not Converged or Bounded:\n{notes}")
    assert code == 0
    assert final.startswith(f"# {TITLE}\n")
    assert all(f"## {heading}" in final for heading in HEADINGS)
    assert record.final_text == final
    assert 120 <= len(final.split()) <= 450  # about 250 words
    completed = Brief.load_toml(project / "brief.toml")
    assert completed.headings[1].key_points  # the Planner filled in what the brief left out
    counts = record.report.counts
    assert counts["primary_writer_requests"] >= 5 and counts["primary_writer_output_tokens"] > 0
    assert counts["scorer_requests"] > 0 and counts["scorer_input_tokens"] > 0
    assert "## Requests and tokens" in report and "## What each pass did" in report
