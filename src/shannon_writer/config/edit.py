"""Changing one setting in a TOML file while keeping its comments and layout."""

from __future__ import annotations

import json
import re
import tomllib
from typing import Any

from shannon_writer.config.errors import SettingsError


def render_value(value: Any) -> str:
    """A value written as TOML."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(render_value(item) for item in value) + "]"
    return json.dumps(str(value), ensure_ascii=False)


def set_in_text(text: str, name: str, value: Any, *, source: str) -> str:
    """Return ``text`` with setting ``name`` (such as ``scorer.model``) set to ``value``.

    The setting's own line is replaced, or added under its [table] header, or the table is
    added at the end. Everything else, comments included, is left as it was. The result is
    parsed again and must hold exactly the new value, otherwise the edit is refused.
    """
    section, _, key = name.rpartition(".")
    new_line = f"{key} = {render_value(value)}"
    lines = text.splitlines()
    header = re.compile(rf"^\s*\[\s*{re.escape(section)}\s*\]\s*(#.*)?$")
    key_line = re.compile(rf"^\s*{re.escape(key)}\s*=")
    any_header = re.compile(r"^\s*\[")

    start = next((i for i, line in enumerate(lines) if header.match(line)), None)
    if start is None:
        if lines and lines[-1].strip():
            lines.append("")
        lines += [f"[{section}]", new_line]
    else:
        end = next(
            (i for i in range(start + 1, len(lines)) if any_header.match(lines[i])), len(lines)
        )
        existing = next((i for i in range(start + 1, end) if key_line.match(lines[i])), None)
        if existing is not None:
            lines[existing] = new_line
        else:
            insert_at = end
            while insert_at > start + 1 and not lines[insert_at - 1].strip():
                insert_at -= 1
            lines.insert(insert_at, new_line)
    result = "\n".join(lines) + "\n"

    try:
        parsed: Any = tomllib.loads(result)
    except tomllib.TOMLDecodeError:
        raise _refused(source, name) from None
    for part in name.split("."):
        parsed = parsed.get(part) if isinstance(parsed, dict) else None
    expected = list(value) if isinstance(value, (list, tuple)) else value
    if parsed != expected:
        raise _refused(source, name)
    return result


def _refused(source: str, name: str) -> SettingsError:
    return SettingsError(
        f"{source}: could not change '{name}' automatically because of how the file is written. "
        "Edit the file by hand."
    )
