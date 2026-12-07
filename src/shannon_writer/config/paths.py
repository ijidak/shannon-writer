"""Where the settings files live."""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path

import platformdirs

APP_NAME = "shannon"
CONFIG_DIR_ENV = "SHANNON_CONFIG_DIR"
USER_FILE_NAME = "config.toml"
CREDENTIALS_FILE_NAME = "credentials.toml"
PROJECT_DIR_NAME = ".shannon"


def config_dir(environ: Mapping[str, str] | None = None) -> Path:
    """The per-user folder that holds config.toml and credentials.toml.

    It is the folder platformdirs gives for the app name "shannon", unless SHANNON_CONFIG_DIR
    names another one (the tests use that, and so can anyone who wants a different place).
    """
    environ = os.environ if environ is None else environ
    override = environ.get(CONFIG_DIR_ENV, "").strip()
    if override:
        return Path(override).expanduser()
    return Path(platformdirs.user_config_dir(APP_NAME))


def user_file(environ: Mapping[str, str] | None = None) -> Path:
    return config_dir(environ) / USER_FILE_NAME


def credentials_file(environ: Mapping[str, str] | None = None) -> Path:
    return config_dir(environ) / CREDENTIALS_FILE_NAME


def project_file_in(project_root: Path) -> Path:
    """The settings file a project at ``project_root`` would have (it may not exist)."""
    return project_root / PROJECT_DIR_NAME / USER_FILE_NAME


def find_project_file(start: Path | None = None) -> Path | None:
    """The nearest .shannon/config.toml in ``start`` or a folder above it, or None."""
    here = (start if start is not None else Path.cwd()).resolve()
    for folder in (here, *here.parents):
        candidate = project_file_in(folder)
        if candidate.is_file():
            return candidate
    return None
