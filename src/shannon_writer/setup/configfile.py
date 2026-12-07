"""Changing several settings in a settings file at once, keeping its comments.

``apply_updates`` sets each named setting (``set_in_text`` from ``config.edit``) or, for a value
of ``None``, removes it. A table left with no settings loses its header. ``save_settings_file``
checks that the result still loads as a whole before it replaces the file.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from shannon_writer.config.edit import set_in_text
from shannon_writer.config.settings import load_settings

_ANY_HEADER = re.compile(r"^\s*\[")


def _header(section: str) -> re.Pattern[str]:
    return re.compile(rf"^\s*\[\s*{re.escape(section)}\s*\]\s*(#.*)?$")


def remove_setting(text: str, name: str) -> str:
    """``text`` without the line that sets ``name``. A table left empty loses its header."""
    section, _, key = name.rpartition(".")
    lines = text.splitlines()
    start = next((i for i, line in enumerate(lines) if _header(section).match(line)), None)
    if start is None:
        return text
    end = next((i for i in range(start + 1, len(lines)) if _ANY_HEADER.match(lines[i])), len(lines))
    key_line = re.compile(rf"^\s*{re.escape(key)}\s*=")
    lines = [line for i, line in enumerate(lines) if not (start < i < end and key_line.match(line))]
    end = next((i for i in range(start + 1, len(lines)) if _ANY_HEADER.match(lines[i])), len(lines))
    body = lines[start + 1 : end]
    if not any(line.strip() and not line.strip().startswith("#") for line in body):
        # Nothing left in the table but comments: drop it whole.
        del lines[start:end]
    collapsed: list[str] = []
    for line in lines:
        if not line.strip() and collapsed and not collapsed[-1].strip():
            continue  # no runs of blank lines where a table used to be
        collapsed.append(line)
    result = "\n".join(collapsed).strip("\n")
    return result + "\n" if result else ""


def apply_updates(text: str, updates: Mapping[str, Any], *, source: str) -> str:
    """Set every setting in ``updates`` (``None`` removes it), in order."""
    for name, value in updates.items():
        if value is None:
            text = remove_setting(text, name)
        else:
            text = set_in_text(text, name, value, source=source)
    return text


def check_loads(path: Path, text: str, environ: Mapping[str, str]) -> None:
    """Raise SettingsError if ``text``, as the user file at ``path``, would not load."""
    load_settings(user_file=path, file_texts={path: text}, environ=environ, use_environment=False)


def save_settings_file(path: Path, text: str, environ: Mapping[str, str]) -> None:
    """Check ``text`` loads, then write it to ``path`` in one step."""
    check_loads(path, text, environ)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)
