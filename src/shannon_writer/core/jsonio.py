"""Saving the shared types to JSON and loading them back unchanged.

Every shared type in ``shannon_writer.core`` is a frozen dataclass that defines two methods:
``to_dict`` (plain dicts, lists, strings and numbers only) and ``from_dict`` (the reverse). This
mixin adds the JSON text and file forms on top of those two. ``X.from_dict(x.to_dict()) == x``
holds for every type, and the tests check it.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Self


class JsonRecord:
    """Mixin for a type that saves to JSON and loads back unchanged."""

    def to_dict(self) -> dict[str, Any]:
        """Return this object as plain JSON-ready data."""
        raise NotImplementedError

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        """Rebuild the object from the data ``to_dict`` produced."""
        raise NotImplementedError

    def to_json(self) -> str:
        """Return this object as JSON text. The same object always gives the same text."""
        return json.dumps(self.to_dict(), indent=2, ensure_ascii=False, allow_nan=False) + "\n"

    @classmethod
    def from_json(cls, text: str) -> Self:
        """Rebuild the object from the text ``to_json`` produced."""
        return cls.from_dict(json.loads(text))

    def save_json(self, path: str | Path) -> None:
        """Write this object to ``path`` as JSON (UTF-8)."""
        Path(path).write_text(self.to_json(), encoding="utf-8")

    @classmethod
    def load_json(cls, path: str | Path) -> Self:
        """Read an object that ``save_json`` wrote."""
        return cls.from_json(Path(path).read_text(encoding="utf-8"))


def as_tuples(record: object, *names: str) -> None:
    """Turn the named fields of a frozen dataclass into tuples, inside its ``__post_init__``.

    The shared types hold their sequences as tuples so that they cannot change and so that two
    equal records compare equal. This lets a caller build one from a list all the same.
    """
    for name in names:
        object.__setattr__(record, name, tuple(getattr(record, name)))


def reject_unknown_keys(data: Mapping[str, Any], allowed: tuple[str, ...], what: str) -> None:
    """Raise ``ValueError`` naming any key of ``data`` that is not in ``allowed``.

    Used by the types a person edits by hand (the brief, the parameters), so a misspelt key is
    reported and not silently ignored.
    """
    unknown = sorted(set(data) - set(allowed))
    if unknown:
        raise ValueError(
            f"{what}: unknown key(s) {', '.join(unknown)}; allowed: {', '.join(allowed)}"
        )
