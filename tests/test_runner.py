"""Tests for ``shannon_writer.runner``: building the components of a run from the settings,
counting what each model used, explaining failures, and writing the report for a person.

No test reaches a model: the Writers are ``FakeWriter``, the scoring model is
``FakeScoringModel``, and where real clients are built from the settings (with a made-up key)
they are closed without sending anything.
"""

from __future__ import annotations

import pytest

import e2e_fakes as fakes
from shannon_writer.config.settings import load_settings
from shannon_writer.core import Parameters
from shannon_writer.core.record import Outcome
from shannon_writer.models import (
    AuthenticationError,
    FakeWriter,
    InsufficientCreditError,
    InvalidJSONError,
    LLMScoringModel,
    NetworkError,
    RateLimitError,
    RequestError,
    UnavailableError,
    UnknownModelError,
)
from shannon_writer.modes.planner import check_outline
from shannon_writer.runner import (
    OUTCOME_MEANING,
    Components,
    SetupProblem,
    TrackedWriter,
    build_components,
    exit_code,
    explain_failure,
    outcome_line,
    render_report,
    signal_chart,
)
from shannon_writer.runner.assemble import DEFERRED_NOTE, SCORING_MAX_TOKENS

MADE_UP_KEY = "made-up-key-for-tests"


# ====================================================================== TrackedWriter


def test_a_tracked_writer_counts_requests_and_tokens():
    writer = TrackedWriter(FakeWriter(["one two", "three"]), "primary writer")
    first = writer.write("system words", "hello there")
    stream = writer.stream("system", "again")
    assert "".join(stream) == "three"
    assert writer.requests == 2
    assert writer.input_tokens == first.input_tokens + stream.reply.input_tokens
    assert writer.output_tokens == first.output_tokens + stream.reply.output_tokens
    assert (writer.provider, writer.model, writer.label) == ("fake", "fake-model", "primary writer")


def test_a_tracked_writer_remembers_failures_but_not_bad_json():
    inner = FakeWriter([RateLimitError("slow down"), "not json", AuthenticationError("401")])
    writer = TrackedWriter(inner, "primary writer")
    with pytest.raises(RateLimitError):
        writer.write("s", "m")
    with pytest.raises(InvalidJSONError):
        writer.write_json("s", "m", {"type": "object"})
    with pytest.raises(AuthenticationError):
        writer.stream("s", "m").read()
    assert set(writer.failures) == {RateLimitError, AuthenticationError}
    assert writer.requests == 3


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (AuthenticationError("401"), "The scoring model rejected the key. Run `shannon doctor`."),
        (InsufficientCreditError("402"), "out of credit"),
        (UnknownModelError("404"), "does not know the scoring model's model (m-1)"),
        (RateLimitError("429"), "rate limiting requests. Wait a minute"),
        (UnavailableError("503"), "busy or down"),
        (NetworkError("no route"), "could not be reached. Check the internet connection"),
        (RequestError("400 bad"), "refused a request (400 bad)"),
    ],
)
def test_failures_are_explained_in_a_sentence_with_a_next_step(error, expected):
    line = explain_failure(error, "scoring model", "m-1")
    assert expected in line
    assert line.startswith("The ") and line.endswith(".")
    assert "`shannon" in line or "try again" in line.lower()


def test_an_explanation_never_carries_a_key():
    line = explain_failure(RequestError("bad key sk-ant-abcdefghijklmnopqrstuvwxyz"), "writer")
    assert "sk-ant-abcdefghijklmnopqrstuvwxyz" not in line


# ====================================================================== Components.assemble


def test_assemble_wires_every_job_to_its_writer():
    first, second = FakeWriter(model="one"), FakeWriter(model="two")
    made = Components.assemble(
        {"primary": first, "secondary": second},
        fakes.scoring_model(),
        roles={"drafter": "secondary", "humanizer": "secondary", "reviewer": "secondary"},
    )
    assert made.planner.writer.inner is first
    assert made.drafter.writer.inner is second
    assert made.finalizer.stitcher.writer.inner is first
    assert made.finalizer.humanizer.writer.inner is second
    by_label = {entry.label: entry for entry in made.usage()}
    assert by_label["primary writer"].jobs == ("planner", "stitcher")
    assert by_label["secondary writer"].jobs == ("drafter", "humanizer")
    assert by_label["scoring model"].jobs == ("scoring",)


def test_assemble_refuses_a_role_without_its_writer_and_bad_parameters():
    with pytest.raises(SetupProblem, match="no secondary writer is configured"):
        Components.assemble(
            {"primary": FakeWriter()}, fakes.scoring_model(), roles={"drafter": "secondary"}
        )
    with pytest.raises(SetupProblem, match="No primary writer"):
        Components.assemble({}, fakes.scoring_model())
    with pytest.raises(SetupProblem, match="parameters are out of range"):
        Components.assemble({"primary": FakeWriter()}, fakes.scoring_model(), Parameters(k_max=-1))


def test_the_controller_is_wired_as_adr_0012_asks():
    made = fakes.components(parameters=Parameters(r_max=2))
    controller = made.controller()
    assert controller.scoring_retries == 0
    assert controller.outline_check is check_outline
    assert controller.planner is made.run_planner
    assert made.run_planner.parameters.r_max == 0  # the Controller drives the re-plans
    assert made.planner.parameters.r_max == 2  # planning before a run re-plans by itself
    assert controller.finalizer is made.finalizer


def test_usage_counts_feed_the_report(tmp_path):
    made = fakes.components()
    plan = made.planner.plan(fakes.full_brief())
    result = made.controller().run(plan.brief, tmp_path / "run", plan=plan)
    counts = result.report.counts
    primary = made.writers["primary"]
    assert counts["primary_writer_requests"] == primary.requests == 4
    assert counts["primary_writer_input_tokens"] == primary.input_tokens > 0
    assert counts["primary_writer_output_tokens"] == primary.output_tokens > 0
    assert counts["scorer_requests"] == made.scoring.usage().requests > 0
    assert "scorer_cache_hits" in counts
    assert all(isinstance(value, int) for value in counts.values())


def test_the_edit_loop_can_run_first_and_the_final_draft_after(tmp_path):
    scoring = fakes.scoring_model()
    writer = fakes.piece_writer()
    made = fakes.components(writer, scoring)
    plan = made.planner.plan(fakes.full_brief())

    edited = made.controller(final_draft=False).run(plan.brief, tmp_path / "edit", plan=plan)
    assert edited.outcome is Outcome.CONVERGED
    assert DEFERRED_NOTE in edited.report.notes
    assert fakes.FILLER not in edited.text
    asked, written = len(scoring.calls), len(writer.calls)

    final = made.controller(repeat=True).run(
        plan.brief, tmp_path / "final", plan=plan, draft=fakes.DRAFT
    )
    assert final.outcome is Outcome.CONVERGED and DEFERRED_NOTE not in final.report.notes
    # The same loop: the same passes, with nothing asked of the scoring model for them again.
    assert [p.to_dict() for p in final.report.passes] == [
        p.to_dict() for p in edited.report.passes
    ]
    assert len(writer.calls) == written + 2  # the stitcher and the humanizer
    assert len(scoring.calls) - asked < asked  # only the final text was measured


def test_problems_are_listed_once_each_and_can_be_forgotten():
    writer = FakeWriter(default=AuthenticationError("401"))
    made = fakes.components(writer)
    for _ in range(2):
        with pytest.raises(Exception):  # noqa: B017 - any fault will do here
            made.planner.plan(fakes.full_brief())
    assert made.problems() == ["The primary writer rejected the key. Run `shannon doctor`."]
    made.forget_problems()
    assert made.problems() == []


def test_a_scoring_model_failure_names_the_scoring_model():
    scoring = LLMScoringModel(FakeWriter(default=AuthenticationError("401")), max_tries=1)
    made = Components.assemble({"primary": fakes.piece_writer()}, scoring)
    assert made.scoring_writer is scoring.writer
    plan = made.planner.plan(fakes.full_brief())
    with pytest.raises(Exception):  # noqa: B017
        made.measurer.measure(
            made.segmenter.segment(fakes.DRAFT, plan.outline), plan.brief, plan.outline
        )
    assert made.problems() == ["The scoring model rejected the key. Run `shannon doctor`."]


# ====================================================================== build_components


def _settings(monkeypatch, tmp_path, **env):
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    return load_settings(project_dir=tmp_path)


def test_build_components_follows_the_settings(monkeypatch, tmp_path):
    settings = _settings(
        monkeypatch,
        tmp_path,
        SHANNON_WRITER_PRIMARY_PROVIDER="anthropic",
        SHANNON_SCORER_PROVIDER="cerebras",
        ANTHROPIC_API_KEY=MADE_UP_KEY,
        CEREBRAS_API_KEY=MADE_UP_KEY,
        SHANNON_PARAM_K_MAX="3",
    )
    cache = tmp_path / "run" / "scoring-cache.jsonl"
    made = build_components(settings, cache)
    try:
        assert made.parameters.k_max == 3  # the parameters section
        primary, scorer = made.usage()
        assert (primary.provider, primary.model) == ("anthropic", settings.writers.primary.model)
        assert primary.jobs == ("planner", "drafter", "stitcher", "humanizer")
        assert (scorer.provider, scorer.model) == ("cerebras", settings.scorer.model)
        assert isinstance(made.scoring, LLMScoringModel)
        assert made.scoring.max_tokens == SCORING_MAX_TOKENS
        assert made.scoring_writer is made.scoring.writer
        assert made.notes == ()
        assert MADE_UP_KEY not in repr(made)
    finally:
        made.close()


def test_build_components_says_which_key_is_missing(monkeypatch, tmp_path):
    settings = _settings(monkeypatch, tmp_path, SHANNON_WRITER_PRIMARY_PROVIDER="anthropic")
    with pytest.raises(SetupProblem) as problem:
        build_components(settings, None)
    assert str(problem.value) == (
        "No API key was found for the primary writer (anthropic). Set the environment variable "
        "ANTHROPIC_API_KEY, or run `shannon setup`."
    )
    settings = _settings(
        monkeypatch, tmp_path, ANTHROPIC_API_KEY=MADE_UP_KEY, SHANNON_SCORER_PROVIDER="cerebras"
    )
    with pytest.raises(SetupProblem, match=r"scoring model \(cerebras\).*CEREBRAS_API_KEY"):
        build_components(settings, None)


def test_build_components_with_a_second_writer(monkeypatch, tmp_path, write_user_file):
    write_user_file("[review]\nenabled = true\n\n[roles]\nhumanizer = \"secondary\"\n")
    settings = _settings(
        monkeypatch,
        tmp_path,
        SHANNON_WRITER_PRIMARY_PROVIDER="anthropic",
        SHANNON_WRITER_SECONDARY_PROVIDER="google",
        SHANNON_SCORER_PROVIDER="cerebras",
        ANTHROPIC_API_KEY=MADE_UP_KEY,
        GEMINI_API_KEY=MADE_UP_KEY,
        CEREBRAS_API_KEY=MADE_UP_KEY,
    )
    made = build_components(settings, None)
    try:
        primary, secondary, _scorer = made.usage()
        assert primary.jobs == ("planner", "drafter", "stitcher")
        assert (secondary.provider, secondary.jobs) == ("google", ("humanizer", "reviewer"))
        # Review is on at the default stages, by the second writer (ADR 0017).
        assert made.notes == ()
        assert made.review_log is not None and made.review_log.stages == ("outline", "draft")
        assert made.review_log.reviewer == f"{secondary.model} (google)"
    finally:
        made.close()


# ====================================================================== the report


def test_every_outcome_has_a_meaning_and_an_exit_code():
    assert set(OUTCOME_MEANING) == set(Outcome)
    assert [exit_code(outcome) for outcome in Outcome] == [0, 0, 1, 2]
    assert [o.value for o in Outcome] == ["converged", "bounded", "partial", "rejected"]
    assert outcome_line(Outcome.BOUNDED).startswith("Bounded: the edit loop stopped at its limit")
    assert outcome_line(Outcome.REJECTED) == "Rejected: no text was produced."


def _finished(tmp_path):
    made = fakes.components()
    plan = made.planner.plan(fakes.full_brief())
    return made, made.controller().run(plan.brief, tmp_path / "run", plan=plan)


def test_the_chart_shows_each_paragraph_before_and_after(tmp_path):
    made, result = _finished(tmp_path)
    before, after = result.report.passes[0].measurement, result.report.final
    chart = signal_chart(before, after, width=8)
    assert chart.splitlines() == [
        "Draft",
        "  p1  ######## 4",
        "  p3  ######## 4",
        "  p4  #### 2",
        "  p6  ######## 4",
        "  p7  #### 2",
        "  signal band: 2 to 8",
        "",
        "After the edit loop",
        "  p1  ######## 4",
        "  p3  ######## 4",
        "  p4  #### 2",
        "  p6  ######## 4",
        "  p7  #### 2",
        "  signal band: 2 to 8",
    ]


def test_the_report_is_for_a_person_and_repeats_exactly(tmp_path):
    made, result = _finished(tmp_path)
    text = render_report(
        result, made.usage(), parameters=made.parameters, final_path=tmp_path / "final.md"
    )
    assert text == render_report(
        result, made.usage(), parameters=made.parameters, final_path=tmp_path / "final.md"
    )
    assert text.startswith(
        "# Report: Keeping basil alive\n\n**Outcome: Converged: the edit loop reached stability"
    )
    assert "The final text (`final.md`) is 82 words long." in text
    assert f"The full record of the run is in `{tmp_path / 'run'}`." in text
    assert "| Noise sentences | 0 | 0 |" in text
    assert "**Signal.** The band is 2 to 8 (0.5 and 2 times the median paragraph signal)." in text
    assert "**Disjointedness.** The preferred band is 0.1 to 0.7." in text
    assert "| 1 | 0.39 | 0.31 | 1 | 0 | 1 | 0 | 0 |" in text
    assert "| 2 | 0.39 | 0.31 | 0 | - | - | - | - |" in text
    assert "(fake), primary writer | planner, drafter, stitcher, humanizer | 4 |" in text
    assert "| fake-scorer (fake), scoring model | scoring |" in text
    assert "The Controller's own counts: plan calls 0, draft calls 1" in text
    assert "primary writer requests" not in text  # the models' counts are in the table only


def test_the_report_names_paragraphs_outside_the_bands(tmp_path):
    def jumpy(request):
        answers = fakes.score(request)
        if "disjointedness" in answers and "Empty the saucer" in request.context:
            answers["disjointedness"] = 9
        return answers

    made = fakes.components(scoring=fakes.scoring_model(default=jumpy))
    plan = made.planner.plan(fakes.full_brief())
    result = made.controller().run(plan.brief, tmp_path / "run", plan=plan)
    text = render_report(result, made.usage(), parameters=made.parameters)
    section = text.split("## Paragraphs outside the preferred bands")[1].split("## ")[0]
    assert "above the band" in section and "disjointedness 0." in section
    assert '"Empty the saucer after ten minutes so the roots do..."' in section


def test_the_report_of_a_rejected_run_says_no_text_was_delivered(tmp_path):
    made = fakes.components(fakes.piece_writer(draft="# Something else\n\nA paragraph.\n"))
    plan = made.planner.plan(fakes.full_brief())
    result = made.controller().run(plan.brief, tmp_path / "run", plan=plan)
    assert result.outcome is Outcome.REJECTED
    text = render_report(result, made.usage())
    assert "**Outcome: Rejected: no text was produced.**" in text
    assert "No text was delivered." in text
    assert "## Final scores" not in text and "## What each pass did" not in text
    assert "## Requests and tokens" in text
