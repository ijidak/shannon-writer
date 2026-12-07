"""Where the settings files live."""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from pathlib import Path

import platformdirs

APP_NAME = "shannon"
CONFIG_DIR_ENV = "SHANNON_CONFIG_DIR"
USER_FILE_NAME = "config.toml"
CREDENTIALS_FILE_NAME = "credentials.toml"
PROJECT_DIR_NAME = ".shannon"


def _uses_xdg_layout() -> bool:
    """True on macOS and Linux, where command-line tools keep settings under ~/.config."""
    return sys.platform == "darwin" or sys.platform.startswith("linux")


def config_dir(environ: Mapping[str, str] | None = None) -> Path:
    """The per-user folder that holds config.toml and credentials.toml.

    In order: the folder SHANNON_CONFIG_DIR names (the tests use this, and so can anyone who
    wants a different place); on macOS and Linux, $XDG_CONFIG_HOME/shannon when XDG_CONFIG_HOME
    is set to an absolute path, otherwise ~/.config/shannon; on any other system, the folder
    platformdirs gives for the app name "shannon". macOS gets ~/.config/shannon rather than
    platformdirs' ~/Library/Application Support/shannon, which is where Mac programs with a
    window keep settings, not where command-line tools do.
    """
    environ = os.environ if environ is None else environ
    override = environ.get(CONFIG_DIR_ENV, "").strip()
    if override:
        return Path(override).expanduser()
    if _uses_xdg_layout():
        xdg = environ.get("XDG_CONFIG_HOME", "").strip()
        if xdg and Path(xdg).is_absolute():
            return Path(xdg) / APP_NAME
        home = environ.get("HOME", "").strip()
        return (Path(home) if home else Path.home()) / ".config" / APP_NAME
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
