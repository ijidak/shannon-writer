"""The README's Settings section must list every setting and environment variable."""

from __future__ import annotations

from pathlib import Path

from shannon_writer.config import defaults
from shannon_writer.config.schema import SPECS

README = (Path(__file__).resolve().parent.parent / "README.md").read_text(encoding="utf-8")


def settings_section() -> str:
    start = README.index("\n## Settings")
    following = README.find("\n## ", start + 1)
    return README[start : following if following != -1 else len(README)]


def test_every_setting_and_variable_is_in_the_readme():
    section = settings_section()
    for spec in SPECS:
        assert f"`{spec.name}`" in section, spec.name
        assert f"`{spec.env_var}`" in section, spec.env_var


def test_every_provider_key_variable_and_the_config_variable_are_in_the_readme():
    section = settings_section()
    for provider in defaults.PROVIDER_DEFAULTS.values():
        assert provider.key_env in section
    assert "SHANNON_CONFIG_DIR" in section


def test_every_config_command_is_in_the_readme():
    section = settings_section()
    for command in ("config path", "config show", "config get", "config set"):
        assert f"shannon {command}" in section
