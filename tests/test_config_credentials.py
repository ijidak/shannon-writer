"""Tests for key lookup, credentials.toml and the file permission check."""

from __future__ import annotations

import os
import stat

import pytest

from shannon_writer.config import paths
from shannon_writer.config.credentials import (
    find_key,
    permission_warning,
    read_credentials,
    store_key,
)
from shannon_writer.config.errors import SettingsError
from shannon_writer.config.settings import load_settings

FAKE_ENV_KEY = "sk-env-made-up-1111"
FAKE_FILE_KEY = "sk-file-made-up-2222"

posix_only = pytest.mark.skipif(os.name == "nt", reason="file modes are POSIX")


def test_a_key_in_the_environment_is_found(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", FAKE_ENV_KEY)
    lookup = find_key("OPENROUTER_API_KEY")
    assert lookup.found
    assert lookup.value == FAKE_ENV_KEY
    assert lookup.where == "environment variable OPENROUTER_API_KEY"


def test_a_key_in_credentials_toml_is_found(write_credentials):
    path = write_credentials(f'GEMINI_API_KEY = "{FAKE_FILE_KEY}"\n')
    lookup = find_key("GEMINI_API_KEY")
    assert lookup.found
    assert lookup.value == FAKE_FILE_KEY
    assert lookup.where == str(path)


def test_the_environment_wins_over_credentials_toml(write_credentials, monkeypatch):
    write_credentials(f'ANTHROPIC_API_KEY = "{FAKE_FILE_KEY}"\n')
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_ENV_KEY)
    lookup = find_key("ANTHROPIC_API_KEY")
    assert lookup.value == FAKE_ENV_KEY
    assert lookup.where.startswith("environment variable")


def test_an_empty_environment_variable_falls_through_to_the_file(write_credentials, monkeypatch):
    write_credentials(f'ANTHROPIC_API_KEY = "{FAKE_FILE_KEY}"\n')
    monkeypatch.setenv("ANTHROPIC_API_KEY", "   ")
    assert find_key("ANTHROPIC_API_KEY").value == FAKE_FILE_KEY


def test_a_missing_key_is_not_found(write_credentials):
    write_credentials(f'OTHER_KEY = "{FAKE_FILE_KEY}"\n')
    lookup = find_key("CEREBRAS_API_KEY")
    assert not lookup.found
    assert lookup.value is None
    assert lookup.describe() == "NOT FOUND"


def test_no_credentials_file_is_fine():
    assert not find_key("CEREBRAS_API_KEY").found
    assert read_credentials(paths.credentials_file()) == {}


def test_the_key_variable_name_can_be_anything(write_credentials):
    write_credentials(f'MY_TEAM_KEY = "{FAKE_FILE_KEY}"\n')
    assert find_key("MY_TEAM_KEY").value == FAKE_FILE_KEY


def test_a_lookup_never_shows_its_key_in_repr_or_str(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", FAKE_ENV_KEY)
    lookup = find_key("OPENROUTER_API_KEY")
    for text in (repr(lookup), str(lookup), f"{lookup}", lookup.describe()):
        assert FAKE_ENV_KEY not in text


def test_a_credentials_file_that_is_not_toml(write_credentials):
    path = write_credentials("OPENROUTER_API_KEY = sk-no-quotes\n")
    with pytest.raises(SettingsError) as raised:
        find_key("OPENROUTER_API_KEY")
    assert str(path) in str(raised.value)
    assert "not valid TOML" in str(raised.value)
    assert "sk-no-quotes" not in str(raised.value)


def test_a_credentials_entry_that_is_not_text(write_credentials):
    path = write_credentials("OPENROUTER_API_KEY = 12345\n")
    with pytest.raises(SettingsError) as raised:
        find_key("OPENROUTER_API_KEY")
    assert str(path) in str(raised.value)
    assert "entry 'OPENROUTER_API_KEY' must be a piece of text" in str(raised.value)
    assert "12345" not in str(raised.value)


# ---- the file permission check ---------------------------------------------------------------


@posix_only
def test_an_owner_only_file_gives_no_warning(write_credentials):
    path = write_credentials('A_KEY = "x"\n', mode=0o600)
    assert permission_warning(path) is None
    assert load_settings().warnings == ()


@posix_only
@pytest.mark.parametrize("mode", [0o644, 0o640, 0o604, 0o666, 0o660])
def test_a_wider_file_gives_a_warning_that_says_how_to_fix_it(write_credentials, mode):
    path = write_credentials('A_KEY = "x"\n', mode=mode)
    warning = permission_warning(path)
    assert warning is not None
    assert str(path) in warning
    assert f"chmod 600 {path}" in warning
    assert load_settings().warnings == (warning,)


@posix_only
def test_a_wider_file_is_still_used(write_credentials):
    write_credentials(f'GEMINI_API_KEY = "{FAKE_FILE_KEY}"\n', mode=0o644)
    assert find_key("GEMINI_API_KEY").value == FAKE_FILE_KEY


def test_a_missing_file_gives_no_warning(user_config_dir):
    assert permission_warning(user_config_dir / "credentials.toml") is None


# ---- saving a key ----------------------------------------------------------------------------


@posix_only
def test_store_key_creates_the_file_readable_by_its_owner_only(user_config_dir):
    path = store_key("OPENROUTER_API_KEY", FAKE_FILE_KEY, user_config_dir / "credentials.toml")
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert find_key("OPENROUTER_API_KEY", credentials_file=path).value == FAKE_FILE_KEY
    assert permission_warning(path) is None


@posix_only
def test_store_key_replaces_one_entry_and_keeps_the_rest(user_config_dir):
    path = user_config_dir / "credentials.toml"
    store_key("OPENROUTER_API_KEY", "old-made-up", path)
    path.write_text(path.read_text() + '# my note\nANTHROPIC_API_KEY = "keep-made-up"\n')
    store_key("OPENROUTER_API_KEY", FAKE_FILE_KEY, path)
    assert read_credentials(path) == {
        "OPENROUTER_API_KEY": FAKE_FILE_KEY,
        "ANTHROPIC_API_KEY": "keep-made-up",
    }
    assert "# my note" in path.read_text()
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


@posix_only
def test_store_key_narrows_a_file_that_was_too_wide(user_config_dir):
    path = user_config_dir / "credentials.toml"
    user_config_dir.mkdir(parents=True)
    path.write_text('A_KEY = "x"\n')
    path.chmod(0o644)
    store_key("GEMINI_API_KEY", FAKE_FILE_KEY, path)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


@pytest.mark.parametrize("bad", ["", "  ", "two\nlines"])
def test_store_key_refuses_a_bad_key_without_echoing_it(user_config_dir, bad):
    with pytest.raises(SettingsError):
        store_key("GEMINI_API_KEY", bad, user_config_dir / "credentials.toml")
    assert not (user_config_dir / "credentials.toml").exists()


def test_store_key_refuses_a_bad_variable_name(user_config_dir):
    with pytest.raises(SettingsError):
        store_key("not a name", FAKE_FILE_KEY, user_config_dir / "credentials.toml")


def test_store_key_survives_quotes_and_backslashes_in_a_key(user_config_dir):
    path = user_config_dir / "credentials.toml"
    awkward = 'ab"cd\\ef'
    store_key("GEMINI_API_KEY", awkward, path)
    assert read_credentials(path)["GEMINI_API_KEY"] == awkward


# ---- looking up the keys a Settings object needs --------------------------------------------


def test_settings_report_where_each_models_key_is(write_user_file, write_credentials, monkeypatch):
    write_user_file(
        '[writers.primary]\nprovider = "anthropic"\n'
        '[writers.secondary]\nprovider = "google"\n'
        '[scorer]\nprovider = "cerebras"\n'
    )
    credentials = write_credentials(f'GEMINI_API_KEY = "{FAKE_FILE_KEY}"\n')
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_ENV_KEY)
    found = {label: lookup for label, _model, lookup in load_settings().key_lookups()}
    assert found["writers.primary"].where == "environment variable ANTHROPIC_API_KEY"
    assert found["writers.secondary"].where == str(credentials)
    assert not found["scorer"].found


def test_a_scorer_that_is_the_primary_writer_is_not_listed_twice(monkeypatch):
    labels = [label for label, _model, _lookup in load_settings().key_lookups()]
    assert labels == ["writers.primary"]


def test_key_for_a_model_returns_its_key(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", FAKE_ENV_KEY)
    settings = load_settings()
    assert settings.key_for(settings.writers.primary).value == FAKE_ENV_KEY
