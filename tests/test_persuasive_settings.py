"""The persuasive settings: the eight limits, the two roles, the fallback when there is no second
writer, the doctor's lines, and the usage table. No model is called and no real settings folder
is read (``conftest.py`` points every path at a temporary folder)."""

from __future__ import annotations

import pytest

import e2e_fakes as fakes
from setup_helpers import FakeProviders
from shannon_writer.cli import main
from shannon_writer.config.errors import SettingsError
from shannon_writer.config.schema import SPEC_BY_NAME, SPECS
from shannon_writer.config.settings import ONE_MODEL_NOTE, load_settings
from shannon_writer.models import FakeWriter
from shannon_writer.runner import Components, build_components
from shannon_writer.setup.doctor import run_doctor

LIMITS = {
    "max_starts": 3,
    "max_rounds": 3,
    "answers_per_question": 1,
    "pause_every": 20,
    "max_revisions": 2,
    "length": 8,
    "accept_rate": 0.4,
    "min_truths": 3,
}
WHOLE = [name for name in LIMITS if name != "accept_rate"]
KEY = "made-up-key-for-tests"

TWO_WRITERS = """
[writers.primary]
provider = "anthropic"

[writers.secondary]
provider = "google"
"""


def problem(write_user_file, text: str) -> str:
    write_user_file(text)
    with pytest.raises(SettingsError) as raised:
        load_settings()
    return str(raised.value)


# ---- the defaults ----------------------------------------------------------------------------


def test_the_limits_default_to_table_3():
    settings = load_settings()
    for name, value in LIMITS.items():
        assert getattr(settings.persuasive, name) == value
        assert settings.value(f"persuasive.{name}") == value
        assert settings.source_of(f"persuasive.{name}") == "built-in default"


def test_the_roles_default_to_a_primary_writer_and_a_secondary_reader(write_user_file):
    write_user_file(TWO_WRITERS)
    settings = load_settings()
    assert settings.roles.persuasive_writer == "primary"
    assert settings.roles.reader == "secondary"
    writer, reader = settings.persuasive_models()
    assert (writer.provider, reader.provider) == ("anthropic", "google")
    assert not settings.one_model_plays_both()
    assert settings.persuasive_notes == ()


def test_each_new_setting_has_a_documented_environment_variable():
    names = [spec.name for spec in SPECS if spec.name.startswith("persuasive.")]
    assert sorted(names) == sorted(f"persuasive.{n}" for n in LIMITS)
    assert SPEC_BY_NAME["persuasive.max_starts"].env_var == "SHANNON_PERSUASIVE_MAX_STARTS"
    assert SPEC_BY_NAME["roles.reader"].env_var == "SHANNON_ROLE_READER"
    assert SPEC_BY_NAME["roles.persuasive_writer"].env_var == "SHANNON_ROLE_PERSUASIVE_WRITER"


def test_the_limits_can_be_set_in_a_file_and_in_the_environment(write_user_file, monkeypatch):
    write_user_file("[persuasive]\nmax_starts = 5\naccept_rate = 0.25\n")
    monkeypatch.setenv("SHANNON_PERSUASIVE_LENGTH", "12")
    settings = load_settings()
    assert settings.persuasive.max_starts == 5
    assert settings.persuasive.accept_rate == 0.25
    assert settings.persuasive.length == 12
    assert settings.persuasive.max_rounds == 3
    assert (
        settings.source_of("persuasive.length") == "environment variable SHANNON_PERSUASIVE_LENGTH"
    )


def test_the_limits_follow_the_same_precedence_as_every_setting(
    write_user_file, write_project_file, monkeypatch
):
    write_user_file("[persuasive]\nmax_rounds = 4\nmax_starts = 4\npause_every = 4\n")
    write_project_file("[persuasive]\nmax_rounds = 5\nmax_starts = 5\n")
    monkeypatch.setenv("SHANNON_PERSUASIVE_MAX_STARTS", "6")
    settings = load_settings()
    assert (settings.persuasive.max_starts, settings.persuasive.max_rounds) == (6, 5)
    assert settings.persuasive.pause_every == 4


# ---- each out-of-range value -----------------------------------------------------------------


@pytest.mark.parametrize("name", WHOLE)
@pytest.mark.parametrize("bad", ["0", "-1"])
def test_a_limit_below_one_is_refused_in_a_file(write_user_file, name, bad):
    message = problem(write_user_file, f"[persuasive]\n{name} = {bad}\n")
    assert f"setting 'persuasive.{name}' must be a whole number of 1 or more" in message


@pytest.mark.parametrize("name", WHOLE)
def test_a_limit_that_is_not_whole_is_refused(write_user_file, name):
    message = problem(write_user_file, f"[persuasive]\n{name} = 2.5\n")
    assert f"setting 'persuasive.{name}' must be a whole number" in message


@pytest.mark.parametrize("name", WHOLE)
def test_a_limit_below_one_is_refused_in_the_environment(monkeypatch, name):
    monkeypatch.setenv(f"SHANNON_PERSUASIVE_{name.upper()}", "0")
    with pytest.raises(SettingsError, match="must be a whole number of 1 or more"):
        load_settings()


@pytest.mark.parametrize("bad", ["-0.1", "1", "1.0", "2"])
def test_an_accept_rate_outside_zero_to_below_one_is_refused(write_user_file, bad):
    message = problem(write_user_file, f"[persuasive]\naccept_rate = {bad}\n")
    assert "setting 'persuasive.accept_rate' must be a number from 0 up to but not including 1" in (
        message
    )


@pytest.mark.parametrize("good", ["0", "0.0", "0.4", "0.99"])
def test_an_accept_rate_inside_the_range_is_accepted(write_user_file, good):
    write_user_file(f"[persuasive]\naccept_rate = {good}\n")
    assert load_settings().persuasive.accept_rate == float(good)


def test_an_accept_rate_that_is_text_is_refused_in_a_file(write_user_file):
    message = problem(write_user_file, '[persuasive]\naccept_rate = "0.4"\n')
    assert "persuasive.accept_rate" in message


def test_an_unknown_limit_is_refused_with_a_hint(write_user_file):
    message = problem(write_user_file, "[persuasive]\nmax_start = 3\n")
    assert "unknown setting 'persuasive.max_start'" in message
    assert "Did you mean 'persuasive.max_starts'?" in message


# ---- config show -----------------------------------------------------------------------------


def test_config_show_lists_the_new_settings(capsys):
    assert main(["config", "show"]) == 0
    out = capsys.readouterr().out
    for name in LIMITS:
        assert f"persuasive.{name}" in out
    assert "roles.persuasive_writer" in out and "roles.reader" in out


def test_config_get_and_set_reach_the_new_settings(capsys):
    assert main(["config", "set", "persuasive.max_starts", "5"]) == 0
    capsys.readouterr()
    assert main(["config", "get", "persuasive.max_starts"]) == 0
    assert capsys.readouterr().out.strip() == "5"
    assert main(["config", "set", "persuasive.accept_rate", "1"]) != 0


# ---- no second writer: the Reader falls back, quietly ----------------------------------------


def test_with_no_second_writer_the_reader_is_the_primary_writer_and_nothing_is_warned():
    settings = load_settings()  # the default reader is "secondary", and nothing is configured
    assert settings.roles.reader == "primary"
    assert settings.source_of("roles.reader") == "primary (no second writer configured)"
    assert settings.persuasive_models()[1] == settings.writers.primary
    assert settings.one_model_plays_both()
    assert settings.warnings == ()  # a user who never writes persuasively sees nothing new
    assert len(settings.persuasive_notes) == 1
    note = settings.persuasive_notes[0]
    assert "roles.reader" in note and "no second writer" in note and "One model plays both" in note


def test_naming_the_secondary_writer_for_either_role_with_none_configured_is_not_an_error(
    write_user_file,
):
    write_user_file('[roles]\nreader = "secondary"\npersuasive_writer = "secondary"\n')
    settings = load_settings()
    assert (settings.roles.reader, settings.roles.persuasive_writer) == ("primary", "primary")
    assert settings.warnings == ()
    assert len(settings.persuasive_notes) == 2


def test_a_role_that_is_not_persuasive_still_needs_its_writer(write_user_file):
    message = problem(write_user_file, '[roles]\ndrafter = "secondary"\n')
    assert "no second writer is configured" in message


def test_naming_the_primary_writer_for_the_reader_needs_no_fallback(write_user_file):
    write_user_file(TWO_WRITERS + '\n[roles]\nreader = "primary"\n')
    settings = load_settings()
    assert settings.persuasive_notes == ()
    assert settings.one_model_plays_both()  # but it is still one model


def test_two_writers_that_are_the_same_model_are_one_model(write_user_file):
    write_user_file(
        '[writers.primary]\nprovider = "anthropic"\nmodel = "same"\n'
        '[writers.secondary]\nprovider = "anthropic"\nmodel = "same"\n'
    )
    assert load_settings().one_model_plays_both()


def test_the_fallback_does_not_change_what_a_run_of_the_outlined_type_sees(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENROUTER_API_KEY", KEY)
    made = build_components(load_settings(project_dir=tmp_path), None)
    try:
        assert made.notes == ()
        assert made.usage()[0].jobs == ("planner", "drafter", "stitcher", "humanizer")
        assert not made.persuasive
    finally:
        made.close()


# ---- Components ------------------------------------------------------------------------------


def two_writers():
    return {"primary": FakeWriter(model="one"), "secondary": FakeWriter(model="two")}


def test_components_take_the_writer_and_the_reader_from_the_roles():
    made = Components.assemble(two_writers(), fakes.scoring_model())
    assert made.persuasive_writer is made.writers["primary"]
    assert made.reader is made.writers["secondary"]
    assert made.persuasive_notes == ()
    assert made.persuasive_players() == {
        "writer": (made.persuasive_writer.provider, "one"),
        "reader": (made.reader.provider, "two"),
    }


def test_the_roles_can_be_swapped():
    made = Components.assemble(
        two_writers(),
        fakes.scoring_model(),
        roles={"persuasive_writer": "secondary", "reader": "primary"},
    )
    assert made.persuasive_writer is made.writers["secondary"]
    assert made.reader is made.writers["primary"]


def test_with_no_secondary_writer_the_reader_is_the_primary_and_a_note_says_one_model_plays_both():
    made = Components.assemble({"primary": FakeWriter(model="solo")}, fakes.scoring_model())
    assert made.reader is made.persuasive_writer is made.writers["primary"]
    assert len(made.persuasive_notes) == 1
    assert "One model plays both" in made.persuasive_notes[0]
    assert made.notes == ()  # the note is for a persuasive run, not for every run


def test_naming_the_secondary_for_the_reader_with_none_configured_is_not_a_setup_problem():
    made = Components.assemble(
        {"primary": FakeWriter()}, fakes.scoring_model(), roles={"reader": "secondary"}
    )
    assert made.reader is made.writers["primary"]
    assert "roles.reader" in made.persuasive_notes[0]
    assert "no second writer" in made.persuasive_notes[0]


def test_the_note_is_not_said_twice_when_the_settings_already_made_it():
    made = Components.assemble(
        {"primary": FakeWriter()},
        fakes.scoring_model(),
        persuasive_notes=["already worked out"],
    )
    assert made.persuasive_notes == ("already worked out",)


def test_two_writers_that_are_the_same_model_get_the_note():
    made = Components.assemble(
        {"primary": FakeWriter(model="same"), "secondary": FakeWriter(model="same")},
        fakes.scoring_model(),
    )
    assert made.persuasive_notes == (
        ONE_MODEL_NOTE.format(model="same", provider=made.writers["primary"].provider),
    )


def test_the_usage_table_names_the_two_jobs_of_a_persuasive_run():
    made = Components.assemble(two_writers(), fakes.scoring_model(), persuasive=True)
    by_label = {entry.label: entry for entry in made.usage()}
    assert by_label["primary writer"].jobs == (
        "planner",
        "drafter",
        "stitcher",
        "humanizer",
        "persuasive_writer",
    )
    assert by_label["secondary writer"].jobs == ("reader",)


def test_the_usage_table_of_an_outlined_run_is_unchanged():
    made = Components.assemble(two_writers(), fakes.scoring_model())
    by_label = {entry.label: entry for entry in made.usage()}
    assert by_label["primary writer"].jobs == ("planner", "drafter", "stitcher", "humanizer")
    assert by_label["secondary writer"].jobs == ()


def test_build_components_carries_the_roles_and_the_notes(monkeypatch, tmp_path, write_user_file):
    write_user_file(TWO_WRITERS)
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEY)
    monkeypatch.setenv("GEMINI_API_KEY", KEY)
    monkeypatch.setenv("SHANNON_SCORER_PROVIDER", "anthropic")
    made = build_components(load_settings(project_dir=tmp_path), None, persuasive=True)
    try:
        assert (made.persuasive_writer.provider, made.reader.provider) == ("anthropic", "google")
        assert made.persuasive_notes == ()
        assert made.usage()[1].jobs == ("reader",)
    finally:
        made.close()


def test_build_components_with_one_writer_records_the_fallback(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENROUTER_API_KEY", KEY)
    made = build_components(load_settings(project_dir=tmp_path), None, persuasive=True)
    try:
        assert made.reader is made.persuasive_writer
        assert len(made.persuasive_notes) == 1 and "roles.reader" in made.persuasive_notes[0]
        assert made.usage()[0].jobs[-2:] == ("persuasive_writer", "reader")
    finally:
        made.close()


# ---- shannon doctor --------------------------------------------------------------------------


def doctor(**options):
    lines: list[str] = []
    code = run_doctor(clients=FakeProviders().clients(), out=lines.append, offline=True, **options)
    return code, "\n".join(lines)


def test_doctor_says_which_model_plays_each_role(write_user_file, monkeypatch):
    write_user_file(TWO_WRITERS)
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEY)
    monkeypatch.setenv("GEMINI_API_KEY", KEY)
    code, text = doctor()
    assert code == 0
    settings = load_settings()
    writer, reader = settings.persuasive_models()
    assert "Persuasive type:" in text
    assert f"{writer.model} ({writer.provider})" in next(
        line for line in text.splitlines() if line.strip().startswith("Writer")
    )
    assert f"{reader.model} ({reader.provider})" in next(
        line for line in text.splitlines() if line.strip().startswith("Reader")
    )
    assert "plays both" not in text


def test_doctor_warns_when_one_model_plays_both(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", KEY)
    code, text = doctor()
    assert code == 0  # a warning, not a failure
    assert "Warning: the same model plays both the Writer and the Reader" in text
    assert "writers.secondary" in text


def test_doctor_still_reports_a_missing_key_as_before(monkeypatch):
    code, text = doctor()
    assert code == 1
    assert "Persuasive type:" in text
