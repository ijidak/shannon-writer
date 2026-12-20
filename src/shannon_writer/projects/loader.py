"""Read a Project's files into a :class:`~shannon_writer.projects.model.ProjectContent`.

The corpus is a few files at the top of the project folder (``docs/projects.md``):

- ``project.toml``: ``name``, optionally ``type``, ``[defaults]`` and ``[persuasive]``.
- ``truths.md`` and ``benefits.md``: Markdown lists, ``- T1: the statement``.
- ``personas/<id>.md``: one soul document each.

Loading only reads. It never creates, changes or removes a file (PJ-7), and it does not stop at
the first mistake: every problem found goes in ``ProjectContent.problems``, with its file and
line, so that one run of ``shannon project check`` names them all.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path
from typing import Any

from shannon_writer.projects.model import (
    Benefit,
    Defaults,
    Persona,
    Problem,
    ProjectContent,
    Truth,
    freeze,
    is_identifier,
)
from shannon_writer.writing_types.choice import NOT_VALID_TOML, TYPE_NOT_A_STRING

PROJECT_FILE = "project.toml"
TRUTHS_FILE = "truths.md"
BENEFITS_FILE = "benefits.md"
PERSONAS_DIR = "personas"

DEFAULTS_KEYS = ("persona", "benefit", "starting_truth", "length")

_ITEM = re.compile(r"^[-*+][ \t]+(?P<text>.*)$")
_ID_HEAD = re.compile(r"^(?P<head>[^:]*?)[ \t]*:[ \t]*(?P<rest>.*)$")
_SOURCE = re.compile(r"^source[ \t]*:[ \t]*(?P<rest>.*)$", re.IGNORECASE)
_FENCE = re.compile(r"^[ \t]*(```|~~~)")
_COMMENT = re.compile(r"<!--.*?(?:-->|\Z)", re.DOTALL)
_HEADING = re.compile(r"^#[ \t]+(?P<name>.+?)[ \t]*#*[ \t]*$")


def load_project(folder: str | Path) -> ProjectContent:
    """Read the project in ``folder`` and return its content, which cannot be changed.

    Raises ``NotADirectoryError`` if ``folder`` is not a folder. Everything else that can be
    wrong with the files is returned in ``problems``, not raised.
    """
    root = Path(folder).expanduser().resolve()
    if not root.is_dir():
        raise NotADirectoryError(f"{root} is not a folder")
    problems: list[Problem] = []
    found: list[str] = []

    name = root.name or str(root)
    type_name: str | None = None
    defaults = Defaults()
    persuasive: dict[str, Any] = {}
    toml_text = _read(root / PROJECT_FILE, PROJECT_FILE, problems, found)
    if toml_text is not None:
        name, type_name, defaults, persuasive = _parse_project_toml(
            toml_text, name, problems
        )

    truths = _parse_items(
        _read(root / TRUTHS_FILE, TRUTHS_FILE, problems, found), TRUTHS_FILE, "truth", problems
    )
    benefits = _parse_items(
        _read(root / BENEFITS_FILE, BENEFITS_FILE, problems, found),
        BENEFITS_FILE,
        "benefit",
        problems,
    )
    personas = _load_personas(root / PERSONAS_DIR, problems, found)

    return ProjectContent(
        name=name,
        type=type_name,
        defaults=defaults,
        persuasive=freeze(persuasive),
        truths=tuple(Truth(i, s, src) for i, s, src in truths),
        benefits=tuple(Benefit(i, s) for i, s, _ in benefits),
        personas=personas,
        problems=tuple(problems),
        files_found=tuple(found),
        root=root,
    )


def _read(path: Path, label: str, problems: list[Problem], found: list[str]) -> str | None:
    """The text of a corpus file with ``\\n`` line ends, or ``None`` if missing or unreadable."""
    if not path.is_file():
        return None
    found.append(label)
    try:
        return path.read_bytes().decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
    except UnicodeDecodeError:
        problems.append(Problem(label, "is not valid UTF-8 text"))
    except OSError as error:
        problems.append(Problem(label, f"cannot be read ({error.strerror or error})"))
    return None


# project.toml ------------------------------------------------------------------------------


def _parse_project_toml(
    text: str, default_name: str, problems: list[Problem]
) -> tuple[str, str | None, Defaults, dict[str, Any]]:
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as error:
        problems.append(Problem(PROJECT_FILE, f"{NOT_VALID_TOML}: {error}"))
        return default_name, None, Defaults(), {}

    name = default_name
    if "name" in data:
        value = data["name"]
        if isinstance(value, str) and value.strip():
            name = value.strip()
        else:
            problems.append(Problem(PROJECT_FILE, "name must be a non-empty string"))

    type_name: str | None = None
    if "type" in data:
        value = data["type"]
        if isinstance(value, str) and value.strip():
            type_name = value.strip()
        else:
            problems.append(Problem(PROJECT_FILE, TYPE_NOT_A_STRING))

    defaults = _parse_defaults(data.get("defaults"), problems)

    persuasive: dict[str, Any] = {}
    if "persuasive" in data:
        if isinstance(data["persuasive"], dict):
            persuasive = data["persuasive"]
        else:
            problems.append(Problem(PROJECT_FILE, "[persuasive] must be a table"))
    return name, type_name, defaults, persuasive


def _parse_defaults(value: Any, problems: list[Problem]) -> Defaults:
    if value is None:
        return Defaults()
    if not isinstance(value, dict):
        problems.append(Problem(PROJECT_FILE, "[defaults] must be a table"))
        return Defaults()
    for key in value:
        if key not in DEFAULTS_KEYS:
            problems.append(
                Problem(
                    PROJECT_FILE,
                    f"[defaults] has an unknown key '{key}' (known: {', '.join(DEFAULTS_KEYS)})",
                )
            )
    chosen: dict[str, Any] = {}
    for key in ("persona", "benefit", "starting_truth"):
        if key in value:
            if isinstance(value[key], str) and value[key].strip():
                chosen[key] = value[key].strip()
            else:
                problems.append(
                    Problem(PROJECT_FILE, f"defaults.{key} must be an identifier in quotes")
                )
    if "length" in value:
        length = value["length"]
        if isinstance(length, int) and not isinstance(length, bool):
            chosen["length"] = length
        else:
            problems.append(Problem(PROJECT_FILE, "defaults.length must be a whole number"))
    return Defaults(**chosen)


# truths.md and benefits.md -----------------------------------------------------------------


def _blank_comments(text: str) -> str:
    """Replace each ``<!-- ... -->`` comment with blank lines, so line numbers stay right."""
    return _COMMENT.sub(lambda m: "\n" * m.group(0).count("\n"), text)


def _parse_items(
    text: str | None, file: str, kind: str, problems: list[Problem]
) -> list[tuple[str, str, str | None]]:
    """The items of a list file as ``(identifier, statement, source)``, in file order.

    A top-level list item (``- T1: the statement``) starts one. Indented lines under it add to
    its statement, except a line that starts ``Source:``, which gives its source. Anything
    before the first item, and any other line that is not part of an item, is a note.
    """
    if text is None:
        return []
    items: list[tuple[str, str, str | None]] = []
    seen: dict[str, int] = {}
    current: _Draft | None = None

    def finish() -> None:
        nonlocal current
        if current is not None:
            current.emit(items, seen, file, kind, problems)
            current = None

    in_fence = False
    for number, line in enumerate(_blank_comments(text).split("\n"), start=1):
        if _FENCE.match(line):
            in_fence = not in_fence
            if not line[:1].isspace():
                finish()
            continue
        if in_fence:
            continue
        match = _ITEM.match(line) if line[:1] not in " \t" else None
        if match is None and line.strip() in ("-", "*", "+") and not line[:1].isspace():
            match = _ITEM.match(line + " ")
        if match is not None:
            finish()
            current = _Draft(number, match.group("text"))
        elif line[:1] in " \t" and line.strip() and current is not None:
            current.add_indented(line.strip())
        elif line.strip() and not line[:1].isspace():
            finish()  # a paragraph or heading after the items: a note
    finish()
    return items


class _Draft:
    """One list item being read."""

    def __init__(self, line: int, first: str) -> None:
        self.line = line
        self.first = first.strip()
        self.statement_lines: list[str] = []
        self.source_lines: list[str] | None = None

    def add_indented(self, text: str) -> None:
        text = re.sub(r"^[-*+][ \t]+", "", text)  # a nested bullet counts as a line
        source = _SOURCE.match(text)
        if source is not None:
            self.source_lines = [source.group("rest").strip()]
        elif self.source_lines is not None:
            self.source_lines.append(text)
        else:
            self.statement_lines.append(text)

    def emit(
        self,
        items: list[tuple[str, str, str | None]],
        seen: dict[str, int],
        file: str,
        kind: str,
        problems: list[Problem],
    ) -> None:
        head = _ID_HEAD.match(self.first)
        identifier = ""
        first_statement = self.first
        if head is not None and head.group("head"):
            candidate = head.group("head")
            if is_identifier(candidate):
                identifier = candidate
                first_statement = head.group("rest")
            elif not re.search(r"\s", candidate):
                problems.append(
                    Problem(
                        file,
                        f"'{candidate}' is not a valid identifier for this {kind} "
                        "(use letters, digits and hyphens, such as T1)",
                        self.line,
                    )
                )
                return
        statement = " ".join(" ".join([first_statement, *self.statement_lines]).split())
        if not identifier:
            problems.append(
                Problem(
                    file,
                    f"this {kind} has no identifier (write it as '- T1: the statement')",
                    self.line,
                )
            )
            return
        if identifier in seen:
            problems.append(
                Problem(
                    file,
                    f"the identifier {identifier} is already used by the {kind} on line "
                    f"{seen[identifier]}",
                    self.line,
                )
            )
            return
        seen[identifier] = self.line
        if not statement:
            problems.append(Problem(file, f"{identifier} has no statement", self.line))
            return
        source = None
        if self.source_lines is not None:
            source = " ".join(" ".join(self.source_lines).split()) or None
        items.append((identifier, statement, source))


# personas/ ---------------------------------------------------------------------------------


def _load_personas(folder: Path, problems: list[Problem], found: list[str]) -> tuple[Persona, ...]:
    if not folder.is_dir():
        return ()
    personas: list[Persona] = []
    for path in sorted(folder.iterdir(), key=lambda p: p.name):
        if path.suffix != ".md" or path.name.startswith(".") or not path.is_file():
            continue
        label = f"{PERSONAS_DIR}/{path.name}"
        text = _read(path, label, problems, found)
        if text is None:
            continue
        identifier = path.stem
        if not is_identifier(identifier):
            problems.append(
                Problem(
                    label,
                    f"'{identifier}' is not a valid identifier for a persona "
                    "(name the file with letters, digits and hyphens)",
                )
            )
            continue
        name = _persona_name(text)
        if name is None and text.strip():  # an empty file is reported as empty, once
            problems.append(
                Problem(label, "has no '# Name' heading, so the persona has no name")
            )
        if name is None:
            name = identifier
        personas.append(Persona(identifier, name, text))
    return tuple(personas)


def _persona_name(text: str) -> str | None:
    """The first ``#`` heading outside a code fence."""
    in_fence = False
    for line in text.split("\n"):
        if _FENCE.match(line):
            in_fence = not in_fence
        elif not in_fence:
            heading = _HEADING.match(line)
            if heading is not None:
                return heading.group("name").strip()
    return None

