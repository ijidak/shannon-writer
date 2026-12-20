"""Prompt files and material for the persuasive flow's two roles, the Reader and the Writer.

The prompts are Markdown files in ``shannon_writer/persuasive/prompts/``. ``load_prompt`` reads
one from a folder of the user's edited copies when it is there, and otherwise the packaged copy,
the same rule as ``shannon_writer.modes._prompting.load_prompt`` for the other modes' prompts.

``plain`` turns a message of ``persuasive.messages`` (or a list or mapping of them) into plain
JSON data, so it can be wrapped as material with ``modes._prompting.material``.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from importlib import resources
from pathlib import Path
from typing import Any

from shannon_writer.core.jsonio import JsonRecord

__all__ = ["load_prompt", "plain"]


def load_prompt(name: str, prompts_dir: str | Path | None = None) -> str:
    """Read the prompt file ``name`` (such as ``"reader.md"``).

    It is read from ``prompts_dir`` when given and the file is there, otherwise from the copy in
    ``shannon_writer/persuasive/prompts/``. A missing file raises ``FileNotFoundError``.
    """
    if prompts_dir is not None:
        path = Path(prompts_dir) / name
        if path.is_file():
            return path.read_text(encoding="utf-8")
    packaged = resources.files("shannon_writer.persuasive").joinpath("prompts", name)
    if not packaged.is_file():
        raise FileNotFoundError(
            f"no prompt file named {name!r} in shannon_writer/persuasive/prompts"
        )
    return packaged.read_text("utf-8")


def plain(value: Any) -> Any:
    """``value`` as plain JSON data: a message becomes its ``to_dict()``, and lists, tuples and
    mappings are converted item by item. Anything else is returned as it is."""
    if isinstance(value, JsonRecord):
        return value.to_dict()
    if isinstance(value, Mapping):
        return {str(key): plain(item) for key, item in value.items()}
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes)):
        return [plain(item) for item in value]
    return value
