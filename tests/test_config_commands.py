"""Tests for ``shannon config path|show|get|set``."""

from __future__ import annotations

import re

import pytest

from shannon_writer.cli import main
from shannon_writer.config.schema import SPECS

# Made-up keys. They must never appear in anything a command prints.
KEYS = {
    "OPENROUTER_API_KEY": "sk-or-made-up-AAAA1111",
    "ANTHROPIC_API_KEY": "sk-ant-made-up-BBBB2222",
    "GEMINI_API_KEY": "gm-made-up-CCCC3333",
    "CEREBRAS_API_KEY": "cb-made-up-DDDD4444",
}


def run(capsys, *argv):
    code = main(["config", *argv])
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def assert_no_key(*texts):
    for text in texts:
        for key in KEYS.values():
            assert key not in text


@pytest.fixture
def keys_everywhere(write_credentials, monkeypatch):
    """Keys in the environment and in credentials.toml, all made up."""
    monkeypatch.setenv("OPENROUTER_API_KEY", KEYS["OPENROUTER_API_KEY"])
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEYS["ANTHROPIC_API_KEY"])
    write_credentials(
        f'GEMINI_API_KEY = "{KEYS["GEMINI_API_KEY"]}"\n'
        f'CEREBRAS_API_KEY = "{KEYS["CEREBRAS_API_KEY"]}"\n'
    )


# ---- path ------------------------------------------------------------------------------------


def test_path_prints_the_three_places(capsys, user_config_dir):
    code, out, _ = run(capsys, "path")
    assert code == 0
    assert f"user settings:     {user_config_dir / 'config.toml'}" in out
    assert f"credentials:       {user_config_dir / 'credentials.toml'}" in out
    assert "(none found from here)" in out


def test_path_flags_print_one_bare_path(capsys, user_config_dir, write_project_file):
    project = write_project_file("")
    assert run(capsys, "path", "--user")[1] == f"{user_config_dir / 'config.toml'}\n"
    assert run(capsys, "path", "--credentials")[1] == f"{user_config_dir / 'credentials.toml'}\n"
    assert run(capsys, "path", "--project")[1].strip() == str(project.resolve())


def test_path_project_with_no_project_file_fails_plainly(capsys):
    code, out, err = run(capsys, "path", "--project")
    assert code == 1
    assert out == ""
    assert "no .shannon/config.toml" in err


# ---- show ------------------------------------------------------------------------------------


def test_show_lists_every_setting_with_its_source(capsys, write_user_file):
    path = write_user_file('[scorer]\nmodel = "tiny"\n')
    code, out, _ = run(capsys, "show")
    assert code == 0
    for spec in SPECS:
        assert spec.name in out
    assert "scorer.model" in out and f"[{path}]" in out
    assert "[built-in default]" in out


def test_show_says_where_the_scorer_model_came_from(capsys):
    _, out, _ = run(capsys, "show")
    scorer_line = next(line for line in out.splitlines() if "scorer.model" in line)
    assert scorer_line.endswith("[default scoring model for openrouter]")


def test_show_says_where_each_key_was_found_and_never_prints_one(
    capsys, keys_everywhere, write_user_file, user_config_dir
):
    write_user_file(
        '[writers.primary]\nprovider = "anthropic"\n'
        '[writers.secondary]\nprovider = "google"\n'
        '[scorer]\nprovider = "cerebras"\n'
    )
    code, out, err = run(capsys, "show")
    assert code == 0
    assert "found in environment variable ANTHROPIC_API_KEY" in out
    assert f"found in {user_config_dir / 'credentials.toml'}" in out
    assert "GEMINI_API_KEY" in out and "CEREBRAS_API_KEY" in out
    assert_no_key(out, err)


def test_show_says_when_a_key_is_missing(capsys):
    _, out, _ = run(capsys, "show")
    assert "NOT FOUND: set OPENROUTER_API_KEY, or add it to" in out


def test_show_prints_the_permission_warning(capsys, write_credentials):
    write_credentials(f'OPENROUTER_API_KEY = "{KEYS["OPENROUTER_API_KEY"]}"\n', mode=0o644)
    _, out, _ = run(capsys, "show")
    assert "Warnings" in out
    assert "chmod 600" in out
    assert_no_key(out)


def test_show_survives_a_broken_credentials_file_without_printing_it(capsys, write_credentials):
    write_credentials(f"OPENROUTER_API_KEY = {KEYS['OPENROUTER_API_KEY']}\n")
    code, out, err = run(capsys, "show")
    assert code == 0
    assert "could not check" in out
    assert_no_key(out, err)


def test_show_reports_a_bad_setting_as_an_error_not_a_traceback(capsys, write_user_file):
    path = write_user_file("[review]\nrounds = 0\n")
    code, out, err = run(capsys, "show")
    assert code == 1
    assert out == ""
    assert err.startswith(f"shannon: {path}: setting 'review.rounds'")


# ---- get -------------------------------------------------------------------------------------


def test_get_prints_one_value_bare(capsys, write_user_file):
    write_user_file('[scorer]\nmodel = "tiny"\n[parameters]\nwindows = [2, 4]\n[review]\n')
    assert run(capsys, "get", "scorer.model")[1] == "tiny\n"
    assert run(capsys, "get", "parameters.windows")[1] == "2, 4\n"
    assert run(capsys, "get", "review.enabled")[1] == "false\n"
    assert run(capsys, "get", "scorer.max_concurrency")[1] == "8\n"
    assert run(capsys, "get", "writers.secondary.model")[1] == "(not set)\n"


def test_get_sees_the_environment(capsys, monkeypatch):
    monkeypatch.setenv("SHANNON_WRITER_PRIMARY_MODEL", "from-env")
    assert run(capsys, "get", "writers.primary.model")[1] == "from-env\n"


def test_get_a_key_variable_prints_its_name_never_a_key(capsys, keys_everywhere):
    code, out, err = run(capsys, "get", "writers.primary.key_env")
    assert (code, out) == (0, "OPENROUTER_API_KEY\n")
    assert_no_key(out, err)


def test_get_a_table_prints_each_member(capsys):
    code, out, _ = run(capsys, "get", "scorer")
    assert code == 0
    assert out.splitlines()[0] == "scorer.provider = openrouter"
    assert "scorer.max_concurrency = 8" in out


def test_get_an_unknown_name_suggests_one(capsys):
    code, out, err = run(capsys, "get", "scorer.modle")
    assert code == 1
    assert out == ""
    assert "There is no setting named 'scorer.modle'. Did you mean scorer.model" in err


# ---- set -------------------------------------------------------------------------------------


def test_set_writes_the_user_file_and_get_reads_it_back(capsys, user_config_dir):
    code, out, _ = run(capsys, "set", "scorer.model", "tiny")
    assert code == 0
    path = user_config_dir / "config.toml"
    assert f"Set scorer.model = tiny in {path}" in out
    assert path.read_text() == '[scorer]\nmodel = "tiny"\n'
    assert run(capsys, "get", "scorer.model")[1] == "tiny\n"


def test_set_keeps_the_comments_in_the_file(capsys, write_user_file):
    path = write_user_file('# my notes\n[scorer]\n# cheap one\nmodel = "old"\n')
    run(capsys, "set", "scorer.model", "new")
    assert path.read_text() == '# my notes\n[scorer]\n# cheap one\nmodel = "new"\n'


def test_set_understands_each_kind_of_value(capsys):
    assert run(capsys, "set", "parameters.windows", "3, 9, 20")[0] == 0
    assert run(capsys, "set", "parameters.eps_plan", "0.2")[0] == 0
    assert run(capsys, "set", "scorer.max_concurrency", "12")[0] == 0
    assert run(capsys, "set", "writers.secondary.provider", "Anthropic")[0] == 0
    assert run(capsys, "set", "review.enabled", "true")[0] == 0
    assert run(capsys, "set", "review.stages", "outline,draft")[0] == 0
    code, out, _ = run(capsys, "show")
    assert code == 0
    # The names are padded to the longest one, so match whatever the padding is.
    assert re.search(r"parameters\.windows\s+= 3, 9, 20", out)
    assert re.search(r"review\.stages\s+= outline, draft", out)


def test_set_with_project_writes_the_project_file(capsys, tmp_path):
    code, out, _ = run(capsys, "set", "--project", "writers.primary.provider", "cerebras")
    assert code == 0
    path = tmp_path / "work" / ".shannon" / "config.toml"
    assert path.read_text() == '[writers.primary]\nprovider = "cerebras"\n'
    assert run(capsys, "get", "writers.primary.provider")[1] == "cerebras\n"
    assert not (tmp_path / "user-config" / "config.toml").exists()


def test_set_with_project_edits_the_project_file_found_above(
    capsys, tmp_path, write_project_file, monkeypatch
):
    path = write_project_file("[review]\nrounds = 2\n")
    deeper = tmp_path / "work" / "sub"
    deeper.mkdir()
    monkeypatch.chdir(deeper)
    run(capsys, "set", "--project", "review.rounds", "3")
    assert path.read_text() == "[review]\nrounds = 3\n"


@pytest.mark.parametrize(
    ("name", "value", "fragment"),
    [
        (
            "scorer.max_concurrency",
            "zero",
            "setting 'scorer.max_concurrency' must be a whole number",
        ),
        ("writers.primary.provider", "openai", "setting 'writers.primary.provider' must be one of"),
        (
            "writers.primary.key_env",
            "sk-ant-made-up-9999",
            "must be the NAME of an environment variable",
        ),
        ("nonsense", "1", "There is no setting named 'nonsense'"),
        ("parameters.delta_lo", "0.95", "must be less than parameters.delta_hi"),
        ("roles.drafter", "secondary", "no second writer is configured"),
    ],
)
def test_set_refuses_a_bad_value_and_leaves_the_file_alone(
    capsys, write_user_file, name, value, fragment
):
    path = write_user_file('[scorer]\nmodel = "keep"\n')
    code, out, err = run(capsys, "set", name, value)
    assert code == 1
    assert out == ""
    assert fragment in err
    assert "sk-ant-made-up-9999" not in err
    assert path.read_text() == '[scorer]\nmodel = "keep"\n'


def test_set_turns_review_on_without_a_second_writer_and_warns(capsys, write_user_file):
    path = write_user_file('[scorer]\nmodel = "keep"\n')
    code, out, err = run(capsys, "set", "review.enabled", "true")
    assert code == 0
    assert "review.enabled = true" in out
    assert "no second writer is configured" in err and "without review" in err
    assert "enabled = true" in path.read_text()


def test_set_warns_when_an_environment_variable_overrides_it(capsys, monkeypatch):
    monkeypatch.setenv("SHANNON_SCORER_MODEL", "from-env")
    code, out, err = run(capsys, "set", "scorer.model", "tiny")
    assert code == 0
    assert "SHANNON_SCORER_MODEL is set, so it overrides this value" in err
    assert run(capsys, "get", "scorer.model")[1] == "from-env\n"


# ---- usage -----------------------------------------------------------------------------------


@pytest.mark.parametrize("sub", ["path", "show", "get", "set"])
def test_every_subcommand_has_help(capsys, sub):
    with pytest.raises(SystemExit) as exit_info:
        main(["config", sub, "--help"])
    assert exit_info.value.code == 0
    assert f"usage: shannon config {sub}" in capsys.readouterr().out


def test_set_help_lists_every_setting_and_its_variable(capsys):
    with pytest.raises(SystemExit):
        main(["config", "set", "--help"])
    out = capsys.readouterr().out
    for spec in SPECS:
        assert spec.name in out
        assert spec.env_var in out


def test_config_without_a_subcommand_is_a_usage_error(capsys):
    with pytest.raises(SystemExit) as exit_info:
        main(["config"])
    assert exit_info.value.code == 2
    assert "usage: shannon config" in capsys.readouterr().err


# ---- no command ever prints a key ------------------------------------------------------------


def test_no_command_output_contains_a_key(
    capsys, keys_everywhere, write_user_file, write_project_file
):
    """Run every command, good and bad, with keys in the environment and in credentials.toml."""
    write_user_file(
        '[writers.primary]\nprovider = "anthropic"\n'
        '[writers.secondary]\nprovider = "google"\n'
        '[scorer]\nprovider = "cerebras"\n'
    )
    everything = [
        ("path",),
        ("path", "--credentials"),
        ("show",),
        ("get", "writers.primary.key_env"),
        ("get", "scorer"),
        ("get", "writers"),
        ("get", "nonsense"),
        ("set", "scorer.model", "tiny"),
        ("set", "writers.primary.key_env", KEYS["ANTHROPIC_API_KEY"]),  # a key pasted by mistake
    ]
    for argv in everything:
        code, out, err = run(capsys, *argv)
        assert_no_key(out, err)
    # A key pasted into a settings file, and a broken credentials file.
    write_project_file(f'api_key = "{KEYS["OPENROUTER_API_KEY"]}"\n')
    for argv in (("show",), ("get", "scorer.model"), ("set", "scorer.model", "x")):
        code, out, err = run(capsys, *argv)
        assert code == 1
        assert_no_key(out, err)


def test_a_key_in_the_environment_variable_that_names_a_variable_is_not_echoed(capsys, monkeypatch):
    monkeypatch.setenv("SHANNON_SCORER_KEY_ENV", KEYS["GEMINI_API_KEY"])
    code, out, err = run(capsys, "show")
    assert code == 1
    assert "SHANNON_SCORER_KEY_ENV" in err
    assert_no_key(out, err)
