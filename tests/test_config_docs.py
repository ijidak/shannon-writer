"""The docs must list every setting and environment variable, and the README must say true things
about the providers.

The full reference is ``docs/settings.md``. The README keeps a short summary and links to it.
"""

from __future__ import annotations

from pathlib import Path

from shannon_writer.config import defaults
from shannon_writer.config.schema import SPECS

ROOT = Path(__file__).resolve().parent.parent
README = (ROOT / "README.md").read_text(encoding="utf-8")
SETTINGS = (ROOT / "docs" / "settings.md").read_text(encoding="utf-8")


def test_every_setting_and_variable_is_in_the_settings_reference():
    for spec in SPECS:
        assert f"`{spec.name}`" in SETTINGS, spec.name
        assert f"`{spec.env_var}`" in SETTINGS, spec.env_var


def test_every_provider_key_variable_and_the_config_variable_are_in_the_settings_reference():
    for provider in defaults.PROVIDER_DEFAULTS.values():
        assert provider.key_env in SETTINGS
    assert "SHANNON_CONFIG_DIR" in SETTINGS


def test_every_config_command_is_in_the_settings_reference():
    for command in ("config path", "config show", "config get", "config set"):
        assert f"shannon {command}" in SETTINGS


def test_the_readme_summarises_the_settings_and_links_to_the_reference():
    start = README.index("\n## Settings")
    following = README.find("\n## ", start + 1)
    section = README[start:following]
    assert "(docs/settings.md)" in section
    for command in ("config path", "config show", "config get", "config set"):
        assert f"shannon {command}" in section
    assert f"all {len(SPECS)} settings" in section  # the count in the README is the real one


def test_the_providers_table_in_the_readme_matches_the_defaults():
    start = README.index("\n## Providers")
    section = README[start : README.find("\n## ", start + 1)]
    for provider in defaults.PROVIDER_DEFAULTS.values():
        for text in (provider.key_env, provider.writing_model, provider.scoring_model):
            assert f"`{text}`" in section, text


def test_the_readme_has_the_sections_a_new_user_needs_in_order():
    headings = [line[3:] for line in README.splitlines() if line.startswith("## ")]
    wanted = [
        "What the program does",
        "Install",
        "First run",
        "Quick start",
        "Settings",
        "Providers",
        "The scoring model",
        "What leaves your machine",
        "Troubleshooting",
    ]
    positions = [headings.index(name) for name in wanted]
    assert positions == sorted(positions)


def test_every_page_the_readme_links_to_exists():
    import re

    for target in re.findall(r"\]\(((?:docs|architecture|system-design|theory)/[^)#]*)", README):
        assert (ROOT / target).exists(), target
    for name in ("CHANGELOG.md", "AGENTS.md", "install.sh"):
        assert (ROOT / name).exists()


def test_every_link_inside_the_readme_points_at_a_heading():
    import re

    def slug(heading: str) -> str:
        text = re.sub(r"[^\w\- ]", "", heading.lower())
        return text.replace(" ", "-")

    slugs = {slug(line.lstrip("#").strip()) for line in README.splitlines() if line.startswith("#")}
    for anchor in re.findall(r"\]\(#([^)]+)\)", README):
        assert anchor in slugs, anchor
