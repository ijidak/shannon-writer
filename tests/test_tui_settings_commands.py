"""/config and /model in the harness, and the status line's model names from the settings."""

from __future__ import annotations

import tomllib

import pytest

from shannon_writer.tui.app import load_models
from shannon_writer.tui.output import RecordingOutput
from shannon_writer.tui.session import Session

KEY = "sk-or-v1-made-up-harness-key-0001"


@pytest.fixture
def session(tmp_path):
    return Session(tmp_path / "essay", output=RecordingOutput())


def table(session, title):
    return next(t for t in session.output.tables() if t[1] == title)


def test_the_harness_fills_the_model_names_from_the_settings(session, write_user_file):
    write_user_file(
        '[writers.primary]\nprovider = "anthropic"\n\n[writers.secondary]\nprovider = "google"\n'
    )
    load_models(session)
    assert session.models.primary == "claude-sonnet-5-5"
    assert session.models.secondary == "gemini-3.8-flash"
    assert session.models.scorer == "claude-haiku-5-5"
    assert "claude-sonnet-5-5 + gemini-3.8-flash" in session.status_line()


def test_a_settings_problem_is_shown_not_raised(session, write_user_file):
    write_user_file("[scorer]\nmax_concurrency = 0\n")
    load_models(session)
    assert "The settings do not load" in session.output.text
    assert session.models.primary is None


def test_config_shows_values_and_where_they_came_from(session, write_user_file, monkeypatch):
    path = write_user_file('[scorer]\nmodel = "openai/gpt-oss-20b"\n')
    monkeypatch.setenv("OPENROUTER_API_KEY", KEY)
    session.handle("/config")
    _, _, columns, rows = table(session, "Settings")
    assert list(columns) == ["Setting", "Value", "From"]
    by_name = {r[0]: r for r in rows}
    assert tuple(by_name["scorer.model"]) == ("scorer.model", "openai/gpt-oss-20b", str(path))
    assert by_name["writers.primary.provider"][2] == "built-in default"
    keys = table(session, "API keys")
    assert "found in environment variable OPENROUTER_API_KEY" in str(keys)
    assert KEY not in session.output.text and KEY not in str(session.output.events)


def test_model_shows_the_three_slots(session, write_user_file):
    write_user_file('[writers.primary]\nprovider = "cerebras"\n')
    session.handle("/model")
    _, _, _, rows = table(session, "Models")
    assert [r[0] for r in rows] == ["primary writer", "secondary writer", "scoring model"]
    assert tuple(rows[0][1:3]) == ("cerebras", "gpt-oss-120b")
    assert rows[1][2] == "not set"
    assert rows[2][3] == "NOT FOUND"


def test_model_changes_the_scorer(session, user_config_dir):
    session.handle("/model scorer openai/gpt-oss-20b")
    config = tomllib.loads((user_config_dir / "config.toml").read_text())
    assert config == {"scorer": {"model": "openai/gpt-oss-20b"}}
    assert session.models.scorer == "openai/gpt-oss-20b"
    assert "Set the scoring model to openai/gpt-oss-20b" in session.output.text


def test_model_changes_provider_and_key_variable(session, user_config_dir, write_user_file):
    write_user_file("# keep me\n[parameters]\nk_max = 4\n")
    session.handle("/model primary anthropic claude-sonnet-5-5")
    text = (user_config_dir / "config.toml").read_text()
    assert "# keep me" in text
    assert tomllib.loads(text)["writers"]["primary"] == {
        "provider": "anthropic",
        "key_env": "ANTHROPIC_API_KEY",
        "model": "claude-sonnet-5-5",
    }
    assert "No key found for anthropic" in session.output.text


def test_model_adds_a_second_writer_on_the_primary_provider(session, user_config_dir):
    session.handle("/model secondary google/gemini-3.8-flash")
    config = tomllib.loads((user_config_dir / "config.toml").read_text())
    assert config["writers"]["secondary"]["provider"] == "openrouter"
    assert session.models.secondary == "google/gemini-3.8-flash"


def test_model_scorer_on_another_provider_uses_that_providers_key(session, user_config_dir):
    session.handle("/model scorer cerebras gpt-oss-120b")
    config = tomllib.loads((user_config_dir / "config.toml").read_text())
    assert config["scorer"] == {
        "provider": "cerebras",
        "key_env": "CEREBRAS_API_KEY",
        "model": "gpt-oss-120b",
    }


@pytest.mark.parametrize("args", ["writer x", "primary", "primary a b c", "scorer nope model"])
def test_model_bad_arguments_show_the_usage(session, user_config_dir, args):
    session.handle(f"/model {args}")
    assert "Usage: /model" in session.output.text
    assert not (user_config_dir / "config.toml").exists()


def test_model_notes_an_environment_override(session, monkeypatch):
    monkeypatch.setenv("SHANNON_SCORER_MODEL", "from-env")
    session.handle("/model scorer something-else")
    assert "still comes from environment variable SHANNON_SCORER_MODEL" in session.output.text
