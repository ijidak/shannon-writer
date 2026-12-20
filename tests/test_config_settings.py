"""Tests for load_settings(): defaults, precedence and every validation message."""

from __future__ import annotations

import pytest

from shannon_writer.config import defaults, paths
from shannon_writer.config.errors import SettingsError
from shannon_writer.config.schema import SPECS
from shannon_writer.config.settings import load_settings

TABLE_2 = {
    "eps_plan": 0.10,
    "rho_open": 0.20,
    "theta_lo": 0.5,
    "theta_hi": 2,
    "delta_lo": 0.1,
    "delta_hi": 0.7,
    "windows": (3, 9),
    "eps_d": 0.02,
    "eps_gamma": 0.05,
    "nu_max": 0,
    "k_max": 5,
    "r_max": 2,
    "t_max": 2,
    "r_exact": 8,
    "eps_r": 0.3,
    "eps_f": 0.05,
}


# ---- defaults --------------------------------------------------------------------------------


def test_with_no_files_everything_is_a_built_in_default():
    settings = load_settings()
    primary = settings.writers.primary
    assert primary.provider == "openrouter"
    assert primary.model == defaults.PROVIDER_DEFAULTS["openrouter"].writing_model
    assert primary.key_env == "OPENROUTER_API_KEY"
    assert settings.writers.secondary is None
    assert settings.review.enabled is False
    assert settings.scorer.max_concurrency == 8
    assert settings.warnings == ()
    assert set(settings.sources.values()) <= {
        "built-in default",
        "same as writers.primary.provider",
        "same as writers.primary.key_env",
        "default scoring model for openrouter",
        "primary (no second writer configured)",
    }


def test_the_parameters_are_the_specifications_table_2_with_exact_names():
    parameters = load_settings().parameters
    assert {name: getattr(parameters, name) for name in TABLE_2} == TABLE_2
    assert set(defaults.DEFAULT_PARAMETERS) == set(TABLE_2)


def test_each_provider_has_a_key_variable_and_two_models():
    assert set(defaults.PROVIDERS) == {"openrouter", "anthropic", "google", "cerebras"}
    assert defaults.DEFAULT_PROVIDER == "openrouter"
    variables = {p: defaults.PROVIDER_DEFAULTS[p].key_env for p in defaults.PROVIDERS}
    assert variables == {
        "openrouter": "OPENROUTER_API_KEY",
        "anthropic": "ANTHROPIC_API_KEY",
        "google": "GEMINI_API_KEY",
        "cerebras": "CEREBRAS_API_KEY",
    }
    for provider in defaults.PROVIDER_DEFAULTS.values():
        assert provider.writing_model and provider.scoring_model


def test_default_roles_are_primary_except_the_reviewer_and_the_reader():
    assert defaults.DEFAULT_ROLES == {
        "planner": "primary",
        "drafter": "primary",
        "stitcher": "primary",
        "humanizer": "primary",
        "reviewer": "secondary",
        "persuasive_writer": "primary",
        "reader": "secondary",
    }


def test_every_setting_has_a_value_and_a_source():
    settings = load_settings()
    for spec in SPECS:
        settings.value(spec.name)
        assert spec.name in settings.sources


# ---- precedence ------------------------------------------------------------------------------


def test_user_file_overrides_the_default(write_user_file):
    write_user_file('[writers.primary]\nmodel = "from-user"\n')
    settings = load_settings()
    assert settings.writers.primary.model == "from-user"
    assert settings.writers.primary.provider == "openrouter"


def test_project_file_overrides_the_user_file(write_user_file, write_project_file):
    write_user_file('[writers.primary]\nmodel = "from-user"\n[review]\nrounds = 3\n')
    write_project_file('[writers.primary]\nmodel = "from-project"\n')
    settings = load_settings()
    assert settings.writers.primary.model == "from-project"
    assert settings.review.rounds == 3  # untouched by the project file


def test_environment_overrides_the_project_file(write_user_file, write_project_file, monkeypatch):
    write_user_file('[scorer]\nmodel = "from-user"\n')
    write_project_file('[scorer]\nmodel = "from-project"\n')
    monkeypatch.setenv("SHANNON_SCORER_MODEL", "from-env")
    settings = load_settings()
    assert settings.scorer.model == "from-env"
    assert settings.sources["scorer.model"] == "environment variable SHANNON_SCORER_MODEL"


def test_full_order_for_one_setting(write_user_file, write_project_file, monkeypatch):
    values = []
    values.append(load_settings().parameters.k_max)  # default
    write_user_file("[parameters]\nk_max = 6\n")
    values.append(load_settings().parameters.k_max)
    write_project_file("[parameters]\nk_max = 7\n")
    values.append(load_settings().parameters.k_max)
    monkeypatch.setenv("SHANNON_PARAM_K_MAX", "8")
    values.append(load_settings().parameters.k_max)
    assert values == [5, 6, 7, 8]


def test_the_reorder_margin_is_set_like_any_other_parameter(write_user_file, monkeypatch):
    """eps_r (ADR 0019): a file sets it, the environment overrides it, and 0 is allowed."""
    assert load_settings().parameters.eps_r == 0.3
    write_user_file("[parameters]\neps_r = 0.5\n")
    assert load_settings().parameters.eps_r == 0.5
    monkeypatch.setenv("SHANNON_PARAM_EPS_R", "0")
    settings = load_settings()
    assert settings.parameters.eps_r == 0
    assert settings.sources["parameters.eps_r"] == "environment variable SHANNON_PARAM_EPS_R"


def test_sources_name_the_file_that_set_each_value(write_user_file, write_project_file):
    user = write_user_file("[parameters]\nk_max = 6\nr_max = 3\n")
    project = write_project_file("[parameters]\nr_max = 4\n")
    sources = load_settings().sources
    assert sources["parameters.k_max"] == str(user)
    assert sources["parameters.r_max"] == str(project)
    assert sources["parameters.t_max"] == "built-in default"


def test_the_project_file_is_found_from_a_folder_below_it(tmp_path, write_project_file):
    project = write_project_file('[writers.primary]\nmodel = "from-project"\n')
    deeper = tmp_path / "work" / "chapters" / "one"
    deeper.mkdir(parents=True)
    settings = load_settings(project_dir=deeper)
    assert settings.paths.project_file == project.resolve()
    assert settings.writers.primary.model == "from-project"


def test_no_project_file_means_none(tmp_path):
    assert load_settings().paths.project_file is None
    assert paths.find_project_file(tmp_path / "work") is None


def test_the_project_file_may_not_be_the_user_file(tmp_path, monkeypatch):
    monkeypatch.setenv("SHANNON_CONFIG_DIR", str(tmp_path / "work" / ".shannon"))
    (tmp_path / "work" / ".shannon").mkdir()
    (tmp_path / "work" / ".shannon" / "config.toml").write_text("[review]\nrounds = 2\n")
    settings = load_settings()
    assert settings.paths.project_file is None
    assert settings.review.rounds == 2


def test_choosing_a_provider_picks_that_providers_defaults(write_user_file):
    write_user_file('[writers.primary]\nprovider = "google"\n')
    primary = load_settings().writers.primary
    assert primary.provider == "google"
    assert primary.model == defaults.PROVIDER_DEFAULTS["google"].writing_model
    assert primary.key_env == "GEMINI_API_KEY"


def test_a_provider_name_in_any_case_is_accepted(write_user_file):
    write_user_file('[writers.primary]\nprovider = "Anthropic"\n')
    assert load_settings().writers.primary.provider == "anthropic"


def test_an_explicit_model_survives_a_provider_change_in_a_higher_file(
    write_user_file, write_project_file
):
    write_user_file('[writers.primary]\nmodel = "my-model"\n')
    write_project_file('[writers.primary]\nprovider = "anthropic"\n')
    primary = load_settings().writers.primary
    assert (primary.provider, primary.model) == ("anthropic", "my-model")


# ---- the environment variables ---------------------------------------------------------------


def test_each_setting_has_its_own_environment_variable():
    names = {spec.env_var for spec in SPECS}
    assert len(names) == len(SPECS)
    assert "SHANNON_WRITER_PRIMARY_MODEL" in names
    assert "SHANNON_WRITER_SECONDARY_PROVIDER" in names
    assert "SHANNON_SCORER_MODEL" in names
    assert "SHANNON_SCORER_MAX_CONCURRENCY" in names
    assert "SHANNON_ROLE_REVIEWER" in names
    assert "SHANNON_REVIEW_STAGES" in names
    assert "SHANNON_PARAM_EPS_PLAN" in names


def test_environment_variables_set_every_kind_of_value(monkeypatch):
    monkeypatch.setenv("SHANNON_WRITER_PRIMARY_PROVIDER", "cerebras")
    monkeypatch.setenv("SHANNON_WRITER_SECONDARY_PROVIDER", "anthropic")
    monkeypatch.setenv("SHANNON_SCORER_MAX_CONCURRENCY", "3")
    monkeypatch.setenv("SHANNON_REVIEW_ENABLED", "yes")
    monkeypatch.setenv("SHANNON_REVIEW_STAGES", "outline, draft")
    monkeypatch.setenv("SHANNON_PARAM_WINDOWS", "2,5,11")
    monkeypatch.setenv("SHANNON_PARAM_EPS_PLAN", "0.25")
    monkeypatch.setenv("SHANNON_ROLE_DRAFTER", "secondary")
    settings = load_settings()
    assert settings.writers.primary.provider == "cerebras"
    assert settings.writers.secondary.provider == "anthropic"
    assert settings.scorer.max_concurrency == 3
    assert settings.review.enabled is True
    assert settings.review.stages == ("outline", "draft")
    assert settings.parameters.windows == (2, 5, 11)
    assert settings.parameters.eps_plan == 0.25
    assert settings.writer_for("drafter").provider == "anthropic"


def test_an_empty_environment_variable_is_ignored(monkeypatch):
    monkeypatch.setenv("SHANNON_WRITER_PRIMARY_MODEL", "  ")
    assert (
        load_settings().writers.primary.model
        == defaults.PROVIDER_DEFAULTS["openrouter"].writing_model
    )


def test_load_settings_can_take_an_explicit_environment(tmp_path):
    environ = {"SHANNON_CONFIG_DIR": str(tmp_path / "elsewhere"), "SHANNON_SCORER_MODEL": "x"}
    settings = load_settings(environ=environ)
    assert settings.scorer.model == "x"
    assert settings.paths.user_file == tmp_path / "elsewhere" / "config.toml"


@pytest.mark.parametrize("platform", ["darwin", "linux"])
def test_on_macos_and_linux_the_folder_is_dot_config_shannon(tmp_path, monkeypatch, platform):
    monkeypatch.delenv("SHANNON_CONFIG_DIR")
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setattr(paths.sys, "platform", platform)
    assert paths.config_dir() == tmp_path / "home" / ".config" / "shannon"
    assert paths.user_file() == tmp_path / "home" / ".config" / "shannon" / "config.toml"
    assert paths.credentials_file() == (
        tmp_path / "home" / ".config" / "shannon" / "credentials.toml"
    )


@pytest.mark.parametrize("platform", ["darwin", "linux"])
def test_xdg_config_home_is_honoured_when_set(tmp_path, monkeypatch, platform):
    monkeypatch.delenv("SHANNON_CONFIG_DIR")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.setattr(paths.sys, "platform", platform)
    assert paths.config_dir() == tmp_path / "xdg" / "shannon"


def test_a_relative_xdg_config_home_is_ignored(tmp_path, monkeypatch):
    monkeypatch.delenv("SHANNON_CONFIG_DIR")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("XDG_CONFIG_HOME", "relative/folder")
    monkeypatch.setattr(paths.sys, "platform", "darwin")
    assert paths.config_dir() == tmp_path / "home" / ".config" / "shannon"


def test_shannon_config_dir_beats_xdg_config_home(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.setattr(paths.sys, "platform", "linux")
    assert paths.config_dir() == tmp_path / "user-config"


def test_on_other_systems_the_folder_is_the_platformdirs_folder(tmp_path, monkeypatch):
    calls = []

    def fake(app_name):
        calls.append(app_name)
        return str(tmp_path / "platform-folder")

    monkeypatch.delenv("SHANNON_CONFIG_DIR")
    monkeypatch.setattr(paths.sys, "platform", "win32")
    monkeypatch.setattr("platformdirs.user_config_dir", fake)
    assert paths.user_file() == tmp_path / "platform-folder" / "config.toml"
    assert paths.credentials_file() == tmp_path / "platform-folder" / "credentials.toml"
    assert calls == ["shannon", "shannon"]


def test_the_default_review_stages_are_outline_and_draft():
    assert load_settings().review.stages == ("outline", "draft")
    assert defaults.REVIEW_STAGES == ("outline", "draft", "final")


# ---- the scorer ------------------------------------------------------------------------------


def test_without_a_scorer_section_the_primary_provider_scores_with_its_scoring_model(
    write_user_file,
):
    write_user_file('[writers.primary]\nprovider = "anthropic"\nmodel = "my-big-model"\n')
    settings = load_settings()
    scorer = settings.scorer
    assert scorer.provider == "anthropic"
    assert scorer.model == defaults.PROVIDER_DEFAULTS["anthropic"].scoring_model
    assert scorer.model != settings.writers.primary.model
    assert scorer.key_env == "ANTHROPIC_API_KEY"
    assert settings.sources["scorer.model"] == "default scoring model for anthropic"
    assert settings.sources["scorer.provider"] == "same as writers.primary.provider"
    assert settings.sources["scorer.key_env"] == "same as writers.primary.key_env"


def test_with_all_defaults_the_scorer_is_openrouters_scoring_model():
    settings = load_settings()
    assert settings.scorer.model == defaults.PROVIDER_DEFAULTS["openrouter"].scoring_model
    assert settings.scorer.model != settings.writers.primary.model
    assert settings.sources["scorer.model"] == "default scoring model for openrouter"


def test_the_scorer_uses_the_primary_writers_key_variable_even_if_it_is_renamed(write_user_file):
    write_user_file('[writers.primary]\nkey_env = "MY_TEAM_KEY"\n')
    assert load_settings().scorer.key_env == "MY_TEAM_KEY"


def test_a_scorer_provider_alone_gets_that_providers_scoring_model_and_key(write_user_file):
    write_user_file('[scorer]\nprovider = "cerebras"\n')
    settings = load_settings()
    scorer = settings.scorer
    assert scorer.model == defaults.PROVIDER_DEFAULTS["cerebras"].scoring_model
    assert scorer.key_env == "CEREBRAS_API_KEY"
    assert scorer.max_concurrency == 8
    assert settings.sources["scorer.model"] == "default scoring model for cerebras"


def test_the_scorer_may_use_a_different_provider_from_both_writers(write_user_file):
    write_user_file(
        '[writers.primary]\nprovider = "anthropic"\n'
        '[writers.secondary]\nprovider = "google"\n'
        '[scorer]\nprovider = "cerebras"\nmodel = "small"\nmax_concurrency = 16\n'
    )
    settings = load_settings()
    assert settings.scorer.provider == "cerebras"
    assert settings.scorer.model == "small"
    assert settings.scorer.max_concurrency == 16
    assert settings.writers.primary.provider != settings.scorer.provider
    assert settings.writers.secondary.provider != settings.scorer.provider


def test_a_scorer_model_alone_keeps_the_primary_writers_provider_and_key(
    write_user_file, monkeypatch
):
    write_user_file('[writers.primary]\nprovider = "anthropic"\n')
    monkeypatch.setenv("SHANNON_SCORER_MODEL", "claude-haiku-5-5")
    scorer = load_settings().scorer
    assert (scorer.provider, scorer.model, scorer.key_env) == (
        "anthropic",
        "claude-haiku-5-5",
        "ANTHROPIC_API_KEY",
    )


def test_a_scorer_key_env_alone_overrides_only_the_key(write_user_file):
    write_user_file('[scorer]\nkey_env = "SCORING_KEY"\n')
    scorer = load_settings().scorer
    assert scorer.key_env == "SCORING_KEY"
    assert scorer.provider == "openrouter"
    assert scorer.model == defaults.PROVIDER_DEFAULTS["openrouter"].scoring_model


def test_a_concurrency_setting_alone_changes_nothing_else(write_user_file):
    write_user_file("[scorer]\nmax_concurrency = 2\n")
    settings = load_settings()
    assert settings.scorer.max_concurrency == 2
    assert settings.scorer.model == defaults.PROVIDER_DEFAULTS["openrouter"].scoring_model


# ---- the second writer, roles and review -----------------------------------------------------


def test_a_second_writer_is_optional_and_gets_its_own_defaults(write_user_file):
    write_user_file('[writers.secondary]\nprovider = "google"\n')
    secondary = load_settings().writers.secondary
    assert secondary.provider == "google"
    assert secondary.model == defaults.PROVIDER_DEFAULTS["google"].writing_model
    assert secondary.key_env == "GEMINI_API_KEY"


def test_with_a_second_writer_the_reviewer_is_the_secondary_by_default(write_user_file):
    write_user_file('[writers.secondary]\nprovider = "anthropic"\n')
    settings = load_settings()
    assert settings.roles.reviewer == "secondary"
    assert settings.writer_for("reviewer").provider == "anthropic"
    assert settings.writer_for("planner").provider == "openrouter"


def test_with_one_writer_the_default_reviewer_falls_back_to_the_primary():
    settings = load_settings()
    assert settings.roles.reviewer == "primary"
    assert settings.writer_for("reviewer") == settings.writers.primary


def test_review_can_be_enabled_with_a_second_writer(write_user_file):
    write_user_file(
        '[writers.secondary]\nprovider = "anthropic"\n'
        '[review]\nenabled = true\nstages = ["draft", "final", "draft"]\nrounds = 2\n'
    )
    review = load_settings().review
    assert review == type(review)(enabled=True, stages=("draft", "final"), rounds=2)


# ---- validation messages ---------------------------------------------------------------------


def problem(write_user_file, text: str) -> str:
    path = write_user_file(text)
    with pytest.raises(SettingsError) as raised:
        load_settings()
    message = str(raised.value)
    assert str(path) in message  # every file problem names the file
    return message


def test_a_file_that_is_not_toml(write_user_file):
    message = problem(write_user_file, "this is = = not toml")
    assert "not valid TOML" in message


def test_an_unknown_setting_suggests_the_nearest_name(write_user_file):
    message = problem(write_user_file, '[writers.primary]\nmodle = "x"\n')
    assert "unknown setting 'writers.primary.modle'" in message
    assert "Did you mean 'writers.primary.model'?" in message


def test_an_unknown_table(write_user_file):
    message = problem(write_user_file, "[extras]\nthing = 1\n")
    assert "unknown setting 'extras'" in message


def test_a_key_written_into_a_settings_file_is_refused_without_being_echoed(write_user_file):
    message = problem(write_user_file, '[writers.primary]\napi_key = "sk-made-up-0000"\n')
    assert "unknown setting 'writers.primary.api_key'" in message
    assert "credentials.toml" in message
    assert "sk-made-up-0000" not in message


def test_a_table_that_is_not_a_table(write_user_file):
    message = problem(write_user_file, 'scorer = "fast"\n')
    assert "'scorer' must be a table" in message


@pytest.mark.parametrize(
    ("text", "setting", "fragment"),
    [
        (
            '[writers.primary]\nprovider = "openai"\n',
            "writers.primary.provider",
            "must be one of openrouter, anthropic, google, cerebras (got 'openai')",
        ),
        ("[writers.primary]\nprovider = 3\n", "writers.primary.provider", "must be one of"),
        (
            '[writers.secondary]\nprovider = "mistral"\n',
            "writers.secondary.provider",
            "must be one of",
        ),
        ('[scorer]\nprovider = "mistral"\n', "scorer.provider", "must be one of"),
        (
            '[writers.primary]\nmodel = ""\n',
            "writers.primary.model",
            "must be a non-empty piece of text",
        ),
        ("[scorer]\nmodel = 4\n", "scorer.model", "must be a non-empty piece of text"),
        (
            '[writers.primary]\nkey_env = "my key"\n',
            "writers.primary.key_env",
            "must be the NAME of an environment variable",
        ),
        (
            '[scorer]\nkey_env = "lowercase_name"\n',
            "scorer.key_env",
            "must be the NAME of an environment variable",
        ),
        (
            "[scorer]\nmax_concurrency = 0\n",
            "scorer.max_concurrency",
            "must be a whole number of 1 or more (got 0)",
        ),
        (
            '[scorer]\nmax_concurrency = "many"\n',
            "scorer.max_concurrency",
            "must be a whole number of 1 or more (got 'many')",
        ),
        ("[scorer]\nmax_concurrency = 2.5\n", "scorer.max_concurrency", "must be a whole number"),
        ("[scorer]\nmax_concurrency = true\n", "scorer.max_concurrency", "must be a whole number"),
        (
            '[roles]\nplanner = "third"\n',
            "roles.planner",
            "must be 'primary' or 'secondary' (got 'third')",
        ),
        ('[review]\nenabled = "yes"\n', "review.enabled", "must be true or false (got 'yes')"),
        ("[review]\nrounds = 0\n", "review.rounds", "must be a whole number of 1 or more"),
        (
            '[review]\nstages = ["outline", "edit"]\n',
            "review.stages",
            "must be a list drawn from outline, draft, final",
        ),
        ('[review]\nstages = "plan"\n', "review.stages", "must be a list drawn from"),
        (
            "[parameters]\neps_plan = 1.5\n",
            "parameters.eps_plan",
            "must be a number from 0 to 1 (got 1.5)",
        ),
        ('[parameters]\neps_plan = "small"\n', "parameters.eps_plan", "must be a number"),
        ("[parameters]\neps_plan = true\n", "parameters.eps_plan", "must be a number"),
        ("[parameters]\ntheta_lo = -1\n", "parameters.theta_lo", "must be a number of 0 or more"),
        ("[parameters]\neps_d = -0.1\n", "parameters.eps_d", "must be a number of 0 or more"),
        ("[parameters]\nnu_max = -1\n", "parameters.nu_max", "must be a whole number of 0 or more"),
        ("[parameters]\nk_max = 1.5\n", "parameters.k_max", "must be a whole number"),
        (
            "[parameters]\nr_exact = 0\n",
            "parameters.r_exact",
            "must be a whole number of 1 or more",
        ),
        ("[parameters]\neps_r = -0.1\n", "parameters.eps_r", "must be a number of 0 or more"),
        (
            "[parameters]\nwindows = []\n",
            "parameters.windows",
            "must be a list of whole numbers of 1 or more",
        ),
        (
            "[parameters]\nwindows = [3, 0]\n",
            "parameters.windows",
            "must be a list of whole numbers",
        ),
        ("[parameters]\nwindows = 3\n", "parameters.windows", "must be a list of whole numbers"),
    ],
)
def test_each_validation_message_names_the_file_and_the_setting(
    write_user_file, text, setting, fragment
):
    message = problem(write_user_file, text)
    assert f"setting '{setting}'" in message
    assert fragment in message


def test_a_bad_key_env_never_repeats_what_was_typed(write_user_file):
    message = problem(write_user_file, '[writers.primary]\nkey_env = "sk-made-up-1234"\n')
    assert "sk-made-up-1234" not in message


def test_the_low_value_of_a_pair_must_be_below_the_high_one(write_user_file):
    message = problem(write_user_file, "[parameters]\ndelta_lo = 0.9\n")
    assert (
        "setting 'parameters.delta_lo' is 0.9, but it must be less than parameters.delta_hi (0.7)"
        in message
    )
    message = problem(write_user_file, "[parameters]\ntheta_hi = 0.4\n")
    assert "setting 'parameters.theta_hi' is 0.4, but it must be greater than" in message


def test_a_role_cannot_use_a_second_writer_that_is_not_configured(write_user_file):
    message = problem(write_user_file, '[roles]\ndrafter = "secondary"\n')
    assert "setting 'roles.drafter' is 'secondary', but no second writer is configured" in message


def test_review_without_a_second_writer_is_a_warning_not_an_error(write_user_file):
    path = write_user_file("[review]\nenabled = true\n")
    settings = load_settings()
    assert settings.review.enabled is True
    assert settings.writers.secondary is None
    (warning,) = [w for w in settings.warnings if w.startswith("review.enabled")]
    assert str(path) in warning
    assert "no second writer is configured" in warning and "without review" in warning


def test_a_bad_project_file_is_named(write_project_file):
    path = write_project_file("[scorer]\nmax_concurrency = 0\n")
    with pytest.raises(SettingsError) as raised:
        load_settings()
    assert str(raised.value).startswith(f"{path}: setting 'scorer.max_concurrency'")


@pytest.mark.parametrize(
    ("variable", "value", "setting"),
    [
        ("SHANNON_WRITER_PRIMARY_PROVIDER", "openai", "writers.primary.provider"),
        ("SHANNON_SCORER_MAX_CONCURRENCY", "lots", "scorer.max_concurrency"),
        ("SHANNON_REVIEW_ENABLED", "maybe", "review.enabled"),
        ("SHANNON_PARAM_WINDOWS", "3,x", "parameters.windows"),
        ("SHANNON_PARAM_EPS_F", "nan", "parameters.eps_f"),
        ("SHANNON_SCORER_KEY_ENV", "not a name", "scorer.key_env"),
    ],
)
def test_a_bad_environment_variable_names_itself_and_the_setting(
    monkeypatch, variable, value, setting
):
    monkeypatch.setenv(variable, value)
    with pytest.raises(SettingsError) as raised:
        load_settings()
    message = str(raised.value)
    assert message.startswith(f"environment variable {variable}: setting '{setting}'")


def test_a_bad_value_is_reported_even_when_a_higher_source_overrides_it(
    write_user_file, monkeypatch
):
    path = write_user_file("[review]\nrounds = 0\n")
    monkeypatch.setenv("SHANNON_REVIEW_ROUNDS", "2")
    with pytest.raises(SettingsError, match=str(path)):
        load_settings()


def test_an_unreadable_settings_file_is_reported(user_config_dir):
    user_config_dir.mkdir(parents=True)
    (user_config_dir / "config.toml").write_bytes(b"\xff\xfe\x00bad")
    with pytest.raises(SettingsError, match="cannot be read"):
        load_settings()
