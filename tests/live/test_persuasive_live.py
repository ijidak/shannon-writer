"""Live test: a whole persuasive run, end to end, with real models, on a tiny made-up project.

**Skipped unless ``SHANNON_LIVE_TESTS=1`` is set and a provider key is in the environment**, so
``uv run pytest`` never reaches the network. Nothing in the ordinary test run, and nothing in the
documentation's examples, sets ``SHANNON_LIVE_TESTS``. It was written to be run by hand, by the
person who wants to know that the whole flow works with real models, before a first run on a
real project. It has not been run by the author of this file (see ``docs/first-persuasive-run.md``).

The project is written inside the test: four truths, one benefit and one persona about a made-up
village footbridge, the same made-up village as ``test_end_to_end_live.py``. The run asks for a
length of 2 (so the starting outline is the smallest, 3 truths), allows the fewest revision passes
the limit allows (1: ``max_revisions`` cannot be 0, and a Reader that says yes to the draft makes
none), and wraps up at 2 accepted questions. It checks that:

- the run finishes without being Rejected, and the exit code is not 2;
- ``shannon check`` passes on its record (every check of the persuasive specification's Table 12
  and the base specification's Table 6);
- the corpus files are exactly the bytes the test wrote (PJ-7);
- the Reader got no more requests than ``--estimate`` says the most could be.

The models are the cheapest suitable ones the live tests know: of the providers with a key, the
first of Google, Cerebras, Anthropic, OpenRouter. The Writer and the Reader are the same model (as
separate requests), and the scoring model is the provider's own default scoring model. Set
``SHANNON_LIVE_<PROVIDER>_MODEL`` to choose another, as the other live tests allow. A run makes a
few dozen small requests, a few cents in all. The settings folder and the project are temporary;
the real ``~/.config/shannon`` is never read. Run it with:

    SHANNON_LIVE_TESTS=1 uv run pytest tests/live/test_persuasive_live.py -v -rs -s
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest
from test_writer_live import LIVE

from shannon_writer.cli import main
from shannon_writer.persuasive.estimate import estimate
from shannon_writer.persuasive.parameters import PersuasiveParameters
from shannon_writer.persuasive.record import EntryKind, read_record

PROVIDERS = ("google", "cerebras", "anthropic", "openrouter")  # cheapest first

PROJECT_TOML = """\
name = "Tarn Hollow footbridge (made up)"
type = "persuasive"

[persuasive]
max_starts = 2
max_rounds = 2
max_revisions = 1
pause_every = 2
"""

TRUTHS = """\
Made up: Tarn Hollow is an invented village. Nothing here is true of any real place.

- T1: The footbridge over the Tarn beck is the only dry way from the east side of Tarn Hollow to
  the school.
  Source: made up for this test
- T2: The road route round the beck takes forty minutes on foot.
  Source: made up for this test
- T3: Larch planks that lose their paint rot within about three years, because the valley is damp
  all winter.
  Source: made up for this test
- T4: The village repaints the bridge in one day each April, with about twenty volunteers.
  Source: made up for this test
"""

BENEFITS = """\
- B1: A bridge that stays open for the school run.
"""

PERSONA = """\
# The parent on the east side

Marta lives on the east side of Tarn Hollow and walks her two children to the school every
weekday morning. She has never been to the village's April working day and assumes it is a social
event for people with time to spare. She believes painting is mostly for looks. She will not
spend a Saturday on something unless she can see what it saves her, and a plain number about her
own weekday morning settles a doubt faster than anything else.
"""

CORPUS = ("project.toml", "truths.md", "benefits.md", "personas/east-side-parent.md")


def _provider_with_key() -> str | None:
    for provider in PROVIDERS:
        if os.environ.get(LIVE[provider][0]):
            return provider
    return None


def _snapshot(root: Path) -> dict[str, bytes]:
    return {name: (root / name).read_bytes() for name in CORPUS}


def test_live_persuasive_run(tmp_path, monkeypatch, capsys):
    if os.environ.get("SHANNON_LIVE_TESTS") != "1":
        pytest.skip("live tests are off; set SHANNON_LIVE_TESTS=1 to run them")
    provider = _provider_with_key()
    if provider is None:
        pytest.skip("no provider key is set (GEMINI_API_KEY, CEREBRAS_API_KEY, ...)")
    model = os.environ.get(f"SHANNON_LIVE_{provider.upper()}_MODEL") or LIVE[provider][1]

    # Temporary settings and project folders, and no settings from the caller's environment.
    for name in list(os.environ):
        if name.startswith("SHANNON_") and name != "SHANNON_LIVE_TESTS":
            monkeypatch.delenv(name)
    monkeypatch.setenv("SHANNON_CONFIG_DIR", str(tmp_path / "config"))
    monkeypatch.setenv("SHANNON_WRITER_PRIMARY_PROVIDER", provider)
    monkeypatch.setenv("SHANNON_WRITER_PRIMARY_MODEL", model)
    monkeypatch.setenv("SHANNON_SCORER_PROVIDER", provider)

    project = tmp_path / "project"
    (project / "personas").mkdir(parents=True)
    (project / "project.toml").write_text(PROJECT_TOML, encoding="utf-8")
    (project / "truths.md").write_text(TRUTHS, encoding="utf-8")
    (project / "benefits.md").write_text(BENEFITS, encoding="utf-8")
    (project / "personas" / "east-side-parent.md").write_text(PERSONA, encoding="utf-8")
    before = _snapshot(project)

    assert main(["project", "check", "--project", str(project)]) == 0
    code = main(["run", "--type", "persuasive", "--project", str(project), "--length", "2"])

    progress = capsys.readouterr().out
    final_path, report_path = project / "final.md", project / "report.md"
    final = final_path.read_text(encoding="utf-8") if final_path.exists() else "(no final.md)"
    runs = sorted(p for p in (project / ".shannon" / "runs").iterdir() if p.is_dir())
    with capsys.disabled():
        print(f"\n==================== progress ({provider}, {model}) ====================")
        print(progress)
        print("==================== final.md ====================")
        print(final)
        print(f"==================== exit code {code} ====================")

    # The run finished, and was not Rejected.
    assert runs, "no run folder was made"
    run_folder = runs[-1]
    summary = json.loads((run_folder / "persuasive-report.json").read_text(encoding="utf-8"))
    assert code != 2 and summary["outcome"] != "rejected", (
        f"the run ended as {summary['outcome']} ({summary['reason']}): "
        + "; ".join(summary.get("notes", []))
    )
    assert report_path.exists() and final_path.exists()

    # The record passes shannon check.
    assert main(["check", str(run_folder)]) == 0, capsys.readouterr().out

    # The corpus files are unchanged (PJ-7).
    assert _snapshot(project) == before

    # The Reader got no more requests than the most --estimate gave (retries aside).
    parameters = PersuasiveParameters(
        max_starts=2, max_rounds=2, max_revisions=1, pause_every=2, length=2
    )
    figures = estimate(parameters, truths=4)
    reader_requests = sum(
        1
        for entry in read_record(run_folder / "record.jsonl").entries
        if entry.kind is EntryKind.READER_REQUEST
    )
    assert reader_requests <= figures.reader_most_largest + 1
