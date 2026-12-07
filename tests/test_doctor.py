"""`shannon doctor` against fake providers: a working setup and each kind of failure."""

from __future__ import annotations

import pytest

from setup_helpers import FakeProviders
from shannon_writer import cli
from shannon_writer.models import (
    AuthenticationError,
    InsufficientCreditError,
    NetworkError,
    RateLimitError,
    RequestError,
    UnavailableError,
    UnknownModelError,
)
from shannon_writer.setup import commands as setup_commands
from shannon_writer.setup.doctor import run_doctor

OR_KEY = "sk-or-v1-made-up-doctor-key-0001"
GEM_KEY = "AIzaMadeUpDoctorKey00000002"
CER_KEY = "csk-made-up-doctor-key-0003"

THREE_MODELS = """
[writers.primary]
provider = "openrouter"
model = "anthropic/claude-sonnet-5.5"

[writers.secondary]
provider = "google"

[scorer]
provider = "cerebras"
"""


def doctor(fake, **options):
    lines: list[str] = []
    code = run_doctor(clients=fake.clients(), out=lines.append, **options)
    return code, "\n".join(lines)


def row(text, slot):
    return next(line for line in text.splitlines() if line.startswith(slot))


@pytest.fixture
def three_models(write_user_file, write_credentials, monkeypatch):
    write_user_file(THREE_MODELS)
    write_credentials(f'GEMINI_API_KEY = "{GEM_KEY}"\n')
    monkeypatch.setenv("OPENROUTER_API_KEY", OR_KEY)
    monkeypatch.setenv("CEREBRAS_API_KEY", CER_KEY)


def test_a_working_setup(three_models):
    fake = FakeProviders()
    code, text = doctor(fake)
    assert code == 0
    primary = row(text, "primary writer")
    for part in (
        "openrouter",
        "anthropic/claude-sonnet-5.5",
        "found in environment variable OPENROUTER_API_KEY",
        "ok",
        "0.25 s",
    ):
        assert part in primary
    secondary = row(text, "secondary writer")
    assert "google" in secondary and "gemini-3.8-flash" in secondary
    assert "credentials.toml" in secondary
    scorer = row(text, "scoring model")
    assert "cerebras" in scorer and "gpt-oss-120b" in scorer
    assert "All 3 models answered." in text
    assert fake.models_called() == [
        ("openrouter", "anthropic/claude-sonnet-5.5"),
        ("google", "gemini-3.8-flash"),
        ("cerebras", "gpt-oss-120b"),
    ]
    for key in (OR_KEY, GEM_KEY, CER_KEY):
        assert key not in text


def test_one_writer_and_the_default_scorer(write_user_file, monkeypatch):
    write_user_file('[writers.primary]\nprovider = "anthropic"\n')
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-made-up-0000")
    code, text = doctor(FakeProviders())
    assert code == 0
    assert "secondary writer" not in text
    assert "claude-haiku-5-5" in row(text, "scoring model")
    assert "All 2 models answered." in text


FAILURES = [
    (AuthenticationError("invalid x-api-key"), "the key was refused", "Check the key"),
    (InsufficientCreditError("out of credit"), "the account is out of credit", "Add credit"),
    (
        UnknownModelError("model not found"),
        "the provider does not know this model",
        "Pick another model",
    ),
    (RateLimitError("slow down"), "rate limited", "try again"),
    (NetworkError("timed out"), "could not reach the provider", "internet connection"),
    (UnavailableError("503"), "the provider is unavailable", "try again"),
    (RequestError("bad request"), "the request was refused", "shannon setup"),
    (RuntimeError("boom"), "unexpected RuntimeError", "shannon setup"),
]


@pytest.mark.parametrize(("problem", "reason", "hint"), FAILURES)
def test_each_kind_of_failure(three_models, problem, reason, hint):
    fake = FakeProviders(failures={("google", "gemini-3.8-flash"): [problem] * 3})
    code, text = doctor(fake)
    assert code == 1
    assert "FAILED" in row(text, "secondary writer")
    assert "ok" in row(text, "primary writer")
    assert "ok" in row(text, "scoring model")
    assert f"secondary writer: {reason}" in text
    assert hint in text
    assert "1 of 3 models failed." in text


def test_a_missing_key(write_user_file, monkeypatch):
    write_user_file(THREE_MODELS)
    monkeypatch.setenv("OPENROUTER_API_KEY", OR_KEY)
    monkeypatch.setenv("CEREBRAS_API_KEY", CER_KEY)
    fake = FakeProviders()
    code, text = doctor(fake)
    assert code == 1
    secondary = row(text, "secondary writer")
    assert "NOT FOUND (GEMINI_API_KEY)" in secondary and "skipped" in secondary
    assert "no key: GEMINI_API_KEY is not set" in text
    assert ("google", "gemini-3.8-flash") not in fake.models_called()


def test_a_key_echoed_by_the_provider_is_not_printed(three_models):
    fake = FakeProviders(failures={OR_KEY: AuthenticationError(f"Incorrect API key: {OR_KEY}")})
    code, text = doctor(fake)
    assert code == 1
    assert OR_KEY not in text
    assert "[redacted]" in text


def test_settings_that_do_not_load(write_user_file):
    write_user_file("[scorer]\nmax_concurrency = 0\n")
    lines: list[str] = []
    code = run_doctor(clients=FakeProviders().clients(), out=lines.append)
    assert code == 1
    assert "the settings do not load" in lines[0]
    assert "scorer.max_concurrency" in lines[0]


def test_offline_only_looks_for_keys(three_models):
    fake = FakeProviders()
    code, text = doctor(fake, offline=True)
    assert code == 0
    assert fake.calls == []
    assert "No requests were sent" in text


def test_no_settings_file_checks_the_defaults(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", OR_KEY)
    code, text = doctor(FakeProviders())
    assert code == 0
    assert "Run 'shannon setup'" in text


def test_the_doctor_command(three_models, monkeypatch, capsys):
    fake = FakeProviders(failures={"cerebras": [NetworkError("down")] * 3})
    monkeypatch.setattr(setup_commands, "Clients", fake.clients)
    assert cli.main(["doctor"]) == 1
    out = capsys.readouterr().out
    assert "FAILED" in row(out, "scoring model")
    for key in (OR_KEY, GEM_KEY, CER_KEY):
        assert key not in out


def test_a_temporary_failure_is_retried_before_it_counts(three_models):
    fake = FakeProviders(
        failures={("google", "gemini-3.8-flash"): [UnavailableError("503"), RateLimitError("429")]}
    )
    code, text = doctor(fake)
    assert code == 0
    assert "ok" in row(text, "secondary writer")
    assert fake.sleeps == [2.0, 2.0]
