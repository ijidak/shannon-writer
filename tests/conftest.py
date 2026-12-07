"""Shared test setup: no test may read or write the real user settings folder or use a real key."""

from __future__ import annotations

import os
from pathlib import Path

import platformdirs
import pytest

PROVIDER_KEY_VARIABLES = (
    "OPENROUTER_API_KEY",
    "ANTHROPIC_API_KEY",
    "GEMINI_API_KEY",
    "CEREBRAS_API_KEY",
)


@pytest.fixture(autouse=True)
def isolated_settings(tmp_path, monkeypatch):
    """Point every settings path at a temporary folder and clear every real key and override."""
    for name in list(os.environ):
        if name.startswith("SHANNON_") or name in PROVIDER_KEY_VARIABLES:
            monkeypatch.delenv(name)
    config_dir = tmp_path / "user-config"
    work_dir = tmp_path / "work"
    work_dir.mkdir()
    monkeypatch.setenv("SHANNON_CONFIG_DIR", str(config_dir))
    monkeypatch.chdir(work_dir)

    def refuse(*_args, **_kwargs):
        raise AssertionError("a test reached for the real per-user config folder")

    monkeypatch.setattr(platformdirs, "user_config_dir", refuse)
    return config_dir


@pytest.fixture
def user_config_dir(isolated_settings) -> Path:
    return isolated_settings


@pytest.fixture
def write_user_file(user_config_dir):
    def write(text: str) -> Path:
        user_config_dir.mkdir(parents=True, exist_ok=True)
        path = user_config_dir / "config.toml"
        path.write_text(text, encoding="utf-8")
        return path

    return write


@pytest.fixture
def write_project_file(tmp_path):
    def write(text: str, folder: Path | None = None) -> Path:
        folder = folder if folder is not None else tmp_path / "work"
        (folder / ".shannon").mkdir(parents=True, exist_ok=True)
        path = folder / ".shannon" / "config.toml"
        path.write_text(text, encoding="utf-8")
        return path

    return write


@pytest.fixture
def write_credentials(user_config_dir):
    def write(text: str, mode: int = 0o600) -> Path:
        user_config_dir.mkdir(parents=True, exist_ok=True)
        path = user_config_dir / "credentials.toml"
        path.write_text(text, encoding="utf-8")
        path.chmod(mode)
        return path

    return write
