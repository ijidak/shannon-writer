"""API keys: looked up in environment variables first, then in credentials.toml.

credentials.toml sits beside config.toml and is a flat list of KEY_NAME = "value" lines, where
KEY_NAME is the variable name a setting's ``key_env`` names::

    OPENROUTER_API_KEY = "..."

The file must be readable by its owner only. A wider file still works, but loading settings
warns about it. Nothing here ever prints or logs a key: a lookup result hides its value from
repr() and str().
"""

from __future__ import annotations

import json
import os
import re
import stat
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from shannon_writer.config import paths
from shannon_writer.config.errors import SettingsError
from shannon_writer.config.schema import ENV_NAME_PATTERN

OWNER_ONLY_MODE = 0o600


@dataclass(frozen=True)
class KeyLookup:
    """The result of looking for one key. ``value`` is the key itself: handle it with care."""

    key_env: str
    found: bool
    where: str | None  # "environment variable NAME" or the credentials file's path
    value: str | None = field(default=None, repr=False)

    def __str__(self) -> str:
        return repr(self)

    def describe(self) -> str:
        """One line that says whether and where the key was found, without the key."""
        return f"found in {self.where}" if self.found else "NOT FOUND"


def read_credentials(path: Path) -> dict[str, str]:
    """The credentials file as {variable name: key}. An absent file is an empty dict."""
    if not path.is_file():
        return {}
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as problem:
        # The decoder's message names a line and column, not the text, so it is safe to show.
        raise SettingsError(f"{path}: not valid TOML ({problem}).") from None
    except (OSError, UnicodeDecodeError) as problem:
        raise SettingsError(f"{path}: cannot be read ({problem.__class__.__name__}).") from None
    keys: dict[str, str] = {}
    for name, value in data.items():
        if not isinstance(value, str):
            raise SettingsError(
                f"{path}: entry '{name}' must be a piece of text, as in {name} = \"...\"."
            )
        keys[name] = value
    return keys


def find_key(
    key_env: str,
    *,
    environ: Mapping[str, str] | None = None,
    credentials_file: Path | None = None,
) -> KeyLookup:
    """Look for the key named ``key_env``: the environment first, then credentials.toml."""
    environ = os.environ if environ is None else environ
    from_environment = environ.get(key_env, "").strip()
    if from_environment:
        return KeyLookup(key_env, True, f"environment variable {key_env}", from_environment)
    path = credentials_file if credentials_file is not None else paths.credentials_file(environ)
    from_file = read_credentials(path).get(key_env, "").strip()
    if from_file:
        return KeyLookup(key_env, True, str(path), from_file)
    return KeyLookup(key_env, False, None)


def permission_warning(path: Path) -> str | None:
    """A sentence to show when the credentials file can be read by anyone but its owner."""
    if os.name == "nt" or not path.is_file():
        return None  # Windows has no owner/group/other mode bits to check
    mode = stat.S_IMODE(path.stat().st_mode)
    if mode & 0o077:
        return (
            f"{path} can be read by other users (mode {mode:04o}). "
            f"Run: chmod 600 {path}"
        )
    return None


def store_key(key_env: str, key: str, path: Path | None = None) -> Path:
    """Save a key in credentials.toml, creating the file readable by its owner only.

    Replaces an existing entry for ``key_env`` and leaves the others (and comments) alone.
    Returns the path written.
    """
    if not ENV_NAME_PATTERN.fullmatch(key_env):
        raise SettingsError(
            "The key's variable name must be in capitals, such as OPENROUTER_API_KEY."
        )
    if not key.strip() or "\n" in key or "\r" in key:
        raise SettingsError("A key must be one non-empty line of text.")
    path = path if path is not None else paths.credentials_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    existing = path.read_text(encoding="utf-8") if path.is_file() else ""
    line = f"{key_env} = {json.dumps(key.strip())}"
    pattern = re.compile(rf"^{re.escape(key_env)}\s*=.*$", re.MULTILINE)
    if pattern.search(existing):
        updated = pattern.sub(lambda _match: line, existing, count=1)
    else:
        updated = existing + ("" if not existing or existing.endswith("\n") else "\n") + line + "\n"
    temporary = path.with_name(path.name + ".tmp")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, OWNER_ONLY_MODE)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(updated)
        os.chmod(temporary, OWNER_ONLY_MODE)
        os.replace(temporary, path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
    return path
