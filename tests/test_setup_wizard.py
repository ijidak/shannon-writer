"""`shannon setup` end to end against fake providers: by questions and by flags."""

from __future__ import annotations

import stat
import tomllib

import pytest

from setup_helpers import FakeProviders
from shannon_writer import cli
from shannon_writer.config.settings import load_settings
from shannon_writer.models import (
    AuthenticationError,
    InsufficientCreditError,
    NetworkError,
    RateLimitError,
    UnavailableError,
    UnknownModelError,
)
from shannon_writer.setup import commands as setup_commands
from shannon_writer.setup.asker import ScriptedAsker
from shannon_writer.setup.configfile import apply_updates, remove_setting
from shannon_writer.setup.wizard import (
    SCORER_EXPLANATION,
    SECONDARY_QUESTION,
    SetupError,
    SetupOptions,
    SetupWizard,
    filter_models,
    needs_setup,
)

OR_KEY = "sk-or-v1-made-up-test-key-0001"
ANT_KEY = "sk-ant-made-up-test-key-0002"
GEM_KEY = "AIzaMadeUpTestKey000000003"
CER_KEY = "csk-made-up-test-key-0004"


def mode(path):
    return stat.S_IMODE(path.stat().st_mode)


def read_toml(path):
    return tomllib.loads(path.read_text(encoding="utf-8"))


def run_wizard(answers, options=None, fake=None):
    fake = fake or FakeProviders()
    asker = ScriptedAsker(answers)
    result = SetupWizard(asker, options or SetupOptions(), clients=fake.clients()).run()
    return result, asker, fake


# --- By questions ------------------------------------------------------------------------------


def test_openrouter_with_a_typed_key(user_config_dir):
    result, asker, fake = run_wizard(
        [
            "",  # route: OpenRouter (the default)
            OR_KEY,  # the key, typed with hidden input
            "sonnet",  # filter the model list: one match
            "n",  # no second writer
            "",  # scorer: the default scoring model
        ]
    )
    config = read_toml(user_config_dir / "config.toml")
    assert config["writers"]["primary"] == {
        "provider": "openrouter",
        "model": "anthropic/claude-sonnet-5.5",
        "key_env": "OPENROUTER_API_KEY",
    }
    assert "secondary" not in config["writers"]
    assert "scorer" not in config  # the default scorer follows the primary writer's provider

    credentials = user_config_dir / "credentials.toml"
    assert mode(credentials) == 0o600
    assert read_toml(credentials) == {"OPENROUTER_API_KEY": OR_KEY}
    assert OR_KEY not in (user_config_dir / "config.toml").read_text()
    assert OR_KEY not in asker.text  # never shown

    # The key was asked for with hidden input, and the model list was offered for completion.
    assert [kind for kind, _ in asker.transcript].count("secret") == 1
    assert any(c and "anthropic/claude-sonnet-5.5" in c for c in asker.completions)
    assert SECONDARY_QUESTION in asker.text
    assert SCORER_EXPLANATION in asker.text
    assert "Use OpenRouter (recommended)" in asker.text

    # One tiny request for the key, one for the chosen model, one for the scorer.
    assert fake.models_called() == [
        ("openrouter", "anthropic/claude-haiku-5.5"),
        ("openrouter", "anthropic/claude-sonnet-5.5"),
        ("openrouter", "anthropic/claude-haiku-5.5"),
    ]
    settings = load_settings()
    assert settings.scorer.model == "anthropic/claude-haiku-5.5"
    assert settings.key_for(settings.writers.primary).value == OR_KEY
    assert result.credentials_file == credentials


def test_model_filter_lists_several_matches_then_takes_the_full_name(user_config_dir):
    _, asker, _ = run_wizard(
        [
            "1",
            OR_KEY,
            "gemini",  # two matches: listed, asked again
            "google/gemini-3.8-flash",
            "n",
            "",
        ]
    )
    assert "2 models match 'gemini'" in asker.text
    config = read_toml(user_config_dir / "config.toml")
    assert config["writers"]["primary"]["model"] == "google/gemini-3.8-flash"


def test_enter_takes_the_default_model(user_config_dir):
    run_wizard(["", OR_KEY, "", "n", ""])
    config = read_toml(user_config_dir / "config.toml")
    assert config["writers"]["primary"]["model"] == "anthropic/claude-sonnet-5.5"


def test_own_keys_with_second_writer_and_scorer_from_another_provider(user_config_dir, monkeypatch):
    monkeypatch.setenv("WORK_ANTHROPIC_KEY", ANT_KEY)
    result, asker, fake = run_wizard(
        [
            "2",  # my own provider keys
            "1",  # Anthropic
            "WORK_ANTHROPIC_KEY",  # the name of a variable that holds the key
            "",  # default writing model
            "y",  # a second writer
            "",  # its provider: the default, the next one (Google)
            GEM_KEY,  # Google key typed in
            "",  # default Google writing model
            "3",  # scorer: a different provider
            "3",  # Cerebras (the list leaves out Anthropic, the primary's provider)
            CER_KEY,
            "",  # Cerebras' default scoring model
        ]
    )
    config = read_toml(user_config_dir / "config.toml")
    assert config["writers"]["primary"] == {
        "provider": "anthropic",
        "model": "claude-sonnet-5-5",
        "key_env": "WORK_ANTHROPIC_KEY",
    }
    assert config["writers"]["secondary"] == {
        "provider": "google",
        "model": "gemini-3.8-flash",
        "key_env": "GEMINI_API_KEY",
    }
    assert config["scorer"] == {
        "provider": "cerebras",
        "model": "gpt-oss-120b",
        "key_env": "CEREBRAS_API_KEY",
    }
    credentials = user_config_dir / "credentials.toml"
    # The key named by an environment variable stays there; typed keys are stored.
    assert read_toml(credentials) == {"GEMINI_API_KEY": GEM_KEY, "CEREBRAS_API_KEY": CER_KEY}
    assert mode(credentials) == 0o600
    for key in (ANT_KEY, GEM_KEY, CER_KEY):
        assert key not in asker.text
    settings = load_settings()
    assert settings.writers.secondary.model == "gemini-3.8-flash"
    assert settings.scorer.provider == "cerebras"
    assert {p for p, _ in fake.models_called()} == {"anthropic", "google", "cerebras"}


def test_a_refused_key_is_asked_for_again(user_config_dir):
    bad = "sk-or-v1-wrong-key-000"
    fake = FakeProviders(failures={bad: AuthenticationError("invalid key", provider="openrouter")})
    _, asker, _ = run_wizard(["", bad, OR_KEY, "", "n", ""], fake=fake)
    assert "the key was refused" in asker.text
    assert read_toml(user_config_dir / "credentials.toml") == {"OPENROUTER_API_KEY": OR_KEY}
    assert bad not in asker.text


def test_an_unknown_model_is_asked_for_again(user_config_dir):
    fake = FakeProviders(
        failures={("anthropic", "claude-nope"): UnknownModelError("no such model")}
    )
    run_wizard(["2", "1", ANT_KEY, "claude-nope", "claude-sonnet-5-5", "n", ""], fake=fake)
    config = read_toml(user_config_dir / "config.toml")
    assert config["writers"]["primary"]["model"] == "claude-sonnet-5-5"


TEMPORARY = [
    (lambda: UnavailableError("503 experiencing high demand"), "is busy or down"),
    (lambda: RateLimitError("429 slow down"), "is rate limiting requests"),
    (lambda: NetworkError("timed out"), "could not be reached"),
]


@pytest.mark.parametrize(("make", "words"), TEMPORARY)
def test_a_temporary_model_failure_is_kept_by_default_when_asked(user_config_dir, make, words):
    fake = FakeProviders(failures={("openrouter", "anthropic/claude-sonnet-5.5"): [make()] * 3})
    result, asker, _ = run_wizard(["", OR_KEY, "", "", "n", ""], fake=fake)  # "" = keep it
    assert f"Could not check anthropic/claude-sonnet-5.5 just now (the provider {words})" in (
        asker.text
    )
    assert "Try the check again" in asker.text and "Choose another model" in asker.text
    config = read_toml(user_config_dir / "config.toml")
    assert config["writers"]["primary"]["model"] == "anthropic/claude-sonnet-5.5"
    assert any("shannon doctor" in note for note in result.notes)
    assert len(fake.sleeps) == 2  # retried twice before asking


@pytest.mark.parametrize(("make", "words"), TEMPORARY)
def test_a_temporary_model_failure_can_be_tried_again(user_config_dir, make, words):
    fake = FakeProviders(failures={("openrouter", "anthropic/claude-sonnet-5.5"): [make()] * 3})
    _, asker, fake = run_wizard(["", OR_KEY, "", "2", "n", ""], fake=fake)  # 2 = try again
    assert asker.text.count("Checking anthropic/claude-sonnet-5.5") == 2
    assert (user_config_dir / "config.toml").is_file()


def test_a_temporary_model_failure_can_lead_to_another_model(user_config_dir):
    fake = FakeProviders(
        failures={("openrouter", "anthropic/claude-sonnet-5.5"): [UnavailableError("503")] * 3}
    )
    run_wizard(["", OR_KEY, "", "3", "gemini-3.8", "n", ""], fake=fake)  # 3 = another model
    config = read_toml(user_config_dir / "config.toml")
    assert config["writers"]["primary"]["model"] == "google/gemini-3.8-flash"


def test_a_temporary_key_check_failure_is_kept(user_config_dir):
    fake = FakeProviders(failures={OR_KEY: [NetworkError("timed out")] * 3})
    _, asker, _ = run_wizard(["", OR_KEY, "", "", "n", ""], fake=fake)
    assert "Could not check the OpenRouter key just now" in asker.text
    assert read_toml(user_config_dir / "credentials.toml") == {"OPENROUTER_API_KEY": OR_KEY}


def test_a_temporary_failure_cleared_by_a_retry_says_nothing(user_config_dir):
    fake = FakeProviders(
        failures={("openrouter", "anthropic/claude-sonnet-5.5"): [UnavailableError("503")]}
    )
    _, asker, _ = run_wizard(["", OR_KEY, "", "n", ""], fake=fake)
    assert "Could not check" not in asker.text
    assert fake.sleeps == [2.0]


def test_out_of_credit_blocks_when_asked(user_config_dir):
    fake = FakeProviders(
        failures={("openrouter", "anthropic/claude-sonnet-5.5"): InsufficientCreditError("402")}
    )
    _, asker, _ = run_wizard(["", OR_KEY, "", "openai/gpt-oss-120b", "n", ""], fake=fake)
    assert "out of credit" in asker.text
    config = read_toml(user_config_dir / "config.toml")
    assert config["writers"]["primary"]["model"] == "openai/gpt-oss-120b"


def test_a_key_found_in_the_environment_is_offered_and_not_copied(user_config_dir, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", OR_KEY)
    _, asker, _ = run_wizard(["", "y", "", "n", ""])
    assert "Found a key for OpenRouter in environment variable OPENROUTER_API_KEY" in asker.text
    assert not (user_config_dir / "credentials.toml").exists()
    assert read_toml(user_config_dir / "config.toml")["writers"]["primary"]["key_env"] == (
        "OPENROUTER_API_KEY"
    )


def test_declining_an_environment_key_stores_the_new_one_under_its_own_name(
    user_config_dir, monkeypatch
):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-v1-old-key-in-env-000")
    run_wizard(["", "n", OR_KEY, "", "n", ""])
    assert read_toml(user_config_dir / "credentials.toml") == {"SHANNON_OPENROUTER_API_KEY": OR_KEY}
    config = read_toml(user_config_dir / "config.toml")
    assert config["writers"]["primary"]["key_env"] == "SHANNON_OPENROUTER_API_KEY"
    assert load_settings().key_for(load_settings().writers.primary).value == OR_KEY


def test_scorer_same_as_the_primary_writer(user_config_dir):
    run_wizard(["", OR_KEY, "", "n", "4"])
    assert read_toml(user_config_dir / "config.toml")["scorer"] == {
        "provider": "openrouter",
        "model": "anthropic/claude-sonnet-5.5",
        "key_env": "OPENROUTER_API_KEY",
    }


def test_scorer_another_model_of_the_same_provider(user_config_dir):
    run_wizard(["", OR_KEY, "", "n", "2", "gpt-oss-20b"])
    assert read_toml(user_config_dir / "config.toml")["scorer"] == {"model": "openai/gpt-oss-20b"}
    assert load_settings().scorer.key_env == "OPENROUTER_API_KEY"


def test_openrouter_second_writer_comes_from_another_maker(user_config_dir):
    run_wizard(["", OR_KEY, "", "y", "", "", ""])
    config = read_toml(user_config_dir / "config.toml")
    assert config["writers"]["secondary"]["model"] == "google/gemini-3.8-flash"
    assert config["writers"]["secondary"]["provider"] == "openrouter"


def test_model_list_failure_falls_back_to_typing_a_name(user_config_dir):
    fake = FakeProviders(catalogue_error=NetworkError("offline"))
    _, asker, _ = run_wizard(["", OR_KEY, "openai/gpt-oss-120b", "n", ""], fake=fake)
    assert "Could not load OpenRouter's model list" in asker.text
    config = read_toml(user_config_dir / "config.toml")
    assert config["writers"]["primary"]["model"] == "openai/gpt-oss-120b"


def test_existing_settings_and_comments_are_kept(user_config_dir, write_user_file):
    write_user_file(
        "# my notes\n"
        '[writers.primary]\nprovider = "anthropic"\n\n'
        '[writers.secondary]\nprovider = "google"\n\n'
        '[scorer]\nmodel = "old"\nmax_concurrency = 3\n\n'
        "[parameters]\nk_max = 7  # more reshuffles\n"
    )
    run_wizard(["y", "", OR_KEY, "", "n", ""])
    text = (user_config_dir / "config.toml").read_text()
    assert "# my notes" in text
    assert "k_max = 7  # more reshuffles" in text
    config = tomllib.loads(text)
    assert config["writers"]["primary"]["provider"] == "openrouter"
    assert "secondary" not in config["writers"]
    assert config["scorer"] == {"max_concurrency": 3}


def test_cancelling_writes_nothing(user_config_dir, capsys):
    fake = FakeProviders()
    asker = ScriptedAsker(["", OR_KEY])  # runs out at the model question, as Ctrl-C would
    code = setup_commands.run_setup_wizard(SetupOptions(), asker=asker, clients=fake.clients())
    assert code == 1
    assert "Setup cancelled. Nothing was written." in asker.text
    assert not (user_config_dir / "config.toml").exists()
    assert not (user_config_dir / "credentials.toml").exists()


# --- By flags ----------------------------------------------------------------------------------


@pytest.fixture
def fake_cli(monkeypatch):
    fake = FakeProviders()
    monkeypatch.setattr(setup_commands, "Clients", fake.clients)
    return fake


def test_flags_yes_with_the_key_in_the_environment(user_config_dir, monkeypatch, fake_cli, capsys):
    monkeypatch.setenv("OPENROUTER_API_KEY", OR_KEY)
    assert cli.main(["setup", "--yes"]) == 0
    config = read_toml(user_config_dir / "config.toml")
    assert config["writers"]["primary"]["model"] == "anthropic/claude-sonnet-5.5"
    assert not (user_config_dir / "credentials.toml").exists()
    out = capsys.readouterr()
    assert OR_KEY not in out.out + out.err
    assert "Wrote" in out.out


def test_flags_for_every_question(user_config_dir, monkeypatch, fake_cli):
    monkeypatch.setenv("ANTHROPIC_API_KEY", ANT_KEY)
    monkeypatch.setenv("GEMINI_API_KEY", GEM_KEY)
    monkeypatch.setenv("CEREBRAS_API_KEY", CER_KEY)
    argv = [
        "setup",
        "--provider", "anthropic",
        "--model", "claude-sonnet-5-5",
        "--secondary-provider", "google",
        "--secondary-model", "gemini-3.8-flash",
        "--scorer-provider", "cerebras",
        "--scorer-model", "gpt-oss-120b",
        "--yes",
    ]  # fmt: skip
    assert cli.main(argv) == 0
    config = read_toml(user_config_dir / "config.toml")
    assert config["writers"]["primary"]["provider"] == "anthropic"
    assert config["writers"]["secondary"]["model"] == "gemini-3.8-flash"
    assert config["scorer"]["provider"] == "cerebras"
    assert not (user_config_dir / "credentials.toml").exists()


def test_flags_key_env_with_store_keys(user_config_dir, monkeypatch, fake_cli):
    monkeypatch.setenv("MY_ROUTER_KEY", OR_KEY)
    assert cli.main(["setup", "--key-env", "MY_ROUTER_KEY", "--store-keys", "--yes"]) == 0
    credentials = user_config_dir / "credentials.toml"
    assert read_toml(credentials) == {"MY_ROUTER_KEY": OR_KEY}
    assert mode(credentials) == 0o600
    assert read_toml(user_config_dir / "config.toml")["writers"]["primary"]["key_env"] == (
        "MY_ROUTER_KEY"
    )


def test_flags_scorer_same_as_primary(user_config_dir, monkeypatch, fake_cli):
    monkeypatch.setenv("CEREBRAS_API_KEY", CER_KEY)
    assert cli.main(["setup", "--provider", "cerebras", "--scorer-same-as-primary", "-y"]) == 0
    assert read_toml(user_config_dir / "config.toml")["scorer"]["model"] == "gpt-oss-120b"


def test_flags_with_no_key_fail_and_write_nothing(user_config_dir, fake_cli, capsys):
    assert cli.main(["setup", "--yes"]) == 1
    assert "No working OpenRouter key" in capsys.readouterr().err
    assert not (user_config_dir / "config.toml").exists()


def test_flags_with_an_unknown_model_fail(user_config_dir, monkeypatch, fake_cli, capsys):
    monkeypatch.setenv("OPENROUTER_API_KEY", OR_KEY)
    fake_cli.failures[("openrouter", "nope/model")] = [UnknownModelError("no such model")]
    assert cli.main(["setup", "--model", "nope/model", "--yes"]) == 1
    assert "does not know this model" in capsys.readouterr().err
    assert not (user_config_dir / "config.toml").exists()


def test_flags_no_check_sends_no_request(user_config_dir, monkeypatch, fake_cli):
    monkeypatch.setenv("OPENROUTER_API_KEY", OR_KEY)
    assert cli.main(["setup", "--yes", "--no-check"]) == 0
    assert fake_cli.calls == []


def test_conflicting_flags_are_a_usage_error(fake_cli, capsys):
    assert cli.main(["setup", "--route", "openrouter", "--provider", "google", "-y"]) == 2
    assert cli.main(["setup", "--no-secondary", "--secondary-model", "x", "-y"]) == 2


def test_a_missing_key_variable_is_reported(user_config_dir, fake_cli, capsys):
    assert cli.main(["setup", "--key-env", "NOT_SET_ANYWHERE", "--yes"]) == 1
    assert "NOT_SET_ANYWHERE" in capsys.readouterr().err


def test_setup_error_when_scripted_key_is_refused(user_config_dir, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", OR_KEY)
    fake = FakeProviders(failures={OR_KEY: AuthenticationError("bad key " + OR_KEY)})
    with pytest.raises(SetupError) as problem:
        SetupWizard(ScriptedAsker(), SetupOptions(yes=True), clients=fake.clients()).run()
    assert OR_KEY not in str(problem.value)  # the provider echoed the key; it is removed


# --- Starting `shannon` with nothing configured ------------------------------------------------


def test_bare_shannon_runs_setup_first_when_nothing_is_configured(monkeypatch):
    from shannon_writer.tui import app

    events = []
    monkeypatch.setattr(app, "is_interactive", lambda: True)
    monkeypatch.setattr(app, "start", lambda **_: events.append("harness") or 0)
    monkeypatch.setattr(
        setup_commands, "run_setup_wizard", lambda *a, **k: events.append("setup") or 0
    )
    assert cli.main([]) == 0
    assert events == ["setup", "harness"]


def test_bare_shannon_skips_setup_when_settings_exist(monkeypatch, write_user_file):
    from shannon_writer.tui import app

    write_user_file('[writers.primary]\nprovider = "anthropic"\n')
    events = []
    monkeypatch.setattr(app, "is_interactive", lambda: True)
    monkeypatch.setattr(app, "start", lambda **_: events.append("harness") or 0)
    monkeypatch.setattr(
        setup_commands, "run_setup_wizard", lambda *a, **k: events.append("setup") or 0
    )
    assert cli.main([]) == 0
    assert events == ["harness"]


def test_bare_shannon_stops_if_setup_is_cancelled(monkeypatch):
    from shannon_writer.tui import app

    events = []
    monkeypatch.setattr(app, "is_interactive", lambda: True)
    monkeypatch.setattr(app, "start", lambda **_: events.append("harness") or 0)
    monkeypatch.setattr(setup_commands, "run_setup_wizard", lambda *a, **k: 1)
    assert cli.main([]) == 1
    assert events == []


def test_needs_setup(monkeypatch, write_user_file, write_project_file):
    assert needs_setup()
    monkeypatch.setenv("SHANNON_WRITER_PRIMARY_PROVIDER", "google")
    assert not needs_setup()
    monkeypatch.delenv("SHANNON_WRITER_PRIMARY_PROVIDER")
    write_project_file("[scorer]\nmax_concurrency = 2\n")
    assert not needs_setup()


# --- Helpers -----------------------------------------------------------------------------------


def test_filter_models():
    ids = ["anthropic/claude-sonnet-5.5", "google/gemini-3.8-flash", "google/gemini-3.5-flash-lite"]
    assert filter_models(ids, "flash lite") == ["google/gemini-3.5-flash-lite"]
    assert filter_models(ids, "GOOGLE/") == [
        "google/gemini-3.8-flash",
        "google/gemini-3.5-flash-lite",
    ]
    assert filter_models(ids, "mistral") == []


def test_remove_setting_drops_an_emptied_table():
    text = '[a]\nx = 1\n\n[scorer]\nmodel = "m"\n\n[b]\ny = 2\n'
    assert remove_setting(text, "scorer.model") == "[a]\nx = 1\n\n[b]\ny = 2\n"
    assert remove_setting(text, "missing.key") == text


def test_apply_updates_sets_and_removes():
    text = apply_updates(
        '[scorer]\nmodel = "m"\nmax_concurrency = 2\n',
        {
            "scorer.model": None,
            "writers.primary.provider": "google",
        },
        source="test",
    )
    assert tomllib.loads(text) == {
        "scorer": {"max_concurrency": 2},
        "writers": {"primary": {"provider": "google"}},
    }


def test_flags_scorer_key_env_alone_uses_the_primary_provider(user_config_dir, monkeypatch):
    fake = FakeProviders()
    monkeypatch.setattr(setup_commands, "Clients", fake.clients)
    monkeypatch.setenv("OPENROUTER_API_KEY", OR_KEY)
    monkeypatch.setenv("SCORING_ROUTER_KEY", "sk-or-v1-made-up-scoring-key-9")
    assert cli.main(["setup", "--scorer-key-env", "SCORING_ROUTER_KEY", "--yes"]) == 0
    assert read_toml(user_config_dir / "config.toml")["scorer"] == {
        "provider": "openrouter",
        "model": "anthropic/claude-haiku-5.5",
        "key_env": "SCORING_ROUTER_KEY",
    }


@pytest.mark.parametrize(("make", "words"), TEMPORARY)
def test_flags_a_temporary_failure_warns_and_writes(
    user_config_dir, monkeypatch, fake_cli, capsys, make, words
):
    monkeypatch.setenv("GEMINI_API_KEY", GEM_KEY)
    fake_cli.failures[("google", "gemini-3.8-flash")] = [make() for _ in range(3)]
    assert cli.main(["setup", "--provider", "google", "--yes"]) == 0
    out = capsys.readouterr().out
    assert (
        f"Could not check gemini-3.8-flash just now (the provider {words}). "
        "Keeping it; run 'shannon doctor' later." in out
    )
    config = read_toml(user_config_dir / "config.toml")
    assert config["writers"]["primary"]["model"] == "gemini-3.8-flash"


@pytest.mark.parametrize(("make", "words"), TEMPORARY)
def test_flags_a_temporary_key_check_failure_warns_and_writes(
    user_config_dir, monkeypatch, fake_cli, capsys, make, words
):
    monkeypatch.setenv("GEMINI_API_KEY", GEM_KEY)
    fake_cli.failures[("google", "gemini-3.5-flash-lite")] = [make() for _ in range(6)]
    assert cli.main(["setup", "--provider", "google", "--yes"]) == 0
    assert "Could not check the Google (Gemini) key just now" in capsys.readouterr().out
    assert (user_config_dir / "config.toml").is_file()


def test_flags_out_of_credit_still_blocks(user_config_dir, monkeypatch, fake_cli, capsys):
    monkeypatch.setenv("GEMINI_API_KEY", GEM_KEY)
    fake_cli.failures[("google", "gemini-3.8-flash")] = [InsufficientCreditError("402")]
    assert cli.main(["setup", "--provider", "google", "--yes"]) == 1
    assert "out of credit" in capsys.readouterr().err
    assert not (user_config_dir / "config.toml").exists()
