"""``shannon project check``, ``show`` and ``init``, and the harness's ``/project``.

These commands read (and, for ``init``, start) the corpus of truths, benefits and personas a
persuasive run writes from. Nothing here calls a model.

Exit codes of ``check``: 0 when the project is complete for the type, 2 when it is not (or
when there is no such folder).
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
from pathlib import Path

from shannon_writer.projects.check import DEFAULT_MIN_TRUTHS, check_complete
from shannon_writer.projects.loader import load_project
from shannon_writer.projects.model import ProjectContent
from shannon_writer.projects.starter import write_starter

INCOMPLETE_EXIT_CODE = 2
FALLBACK_TYPE = "persuasive"
"""What ``check`` checks for when neither ``--type`` nor project.toml names a type: a project is
a corpus, and ``outlined`` would pass on an empty folder."""

EPILOG = """\
A project is the folder you start shannon in (or the one --project names). Its corpus is a few
files at the top of it: project.toml, truths.md, benefits.md and personas/<id>.md. The format,
with an example, is in docs/projects.md.

examples:
  shannon project init                  # write starter files with an example of each kind
  shannon project check                 # is this project complete? exit 0 yes, 2 no
  shannon project check --type persuasive --project ~/writing/kettle-shop
  shannon project show                  # the name, version, counts and every item
"""


def configure_parser(parser: argparse.ArgumentParser) -> None:
    parser.formatter_class = argparse.RawDescriptionHelpFormatter
    parser.epilog = EPILOG
    sub = parser.add_subparsers(dest="project_command", metavar="<action>", required=True)

    check = sub.add_parser(
        "check",
        prog="shannon project check",
        description=(
            "Check that the project is complete for a writing type. Prints each problem with "
            "its file, and exits 0 when there is none and 2 when there is one."
        ),
        help="check that the project is complete for a type",
    )
    _add_folder(check)
    check.add_argument(
        "--type",
        dest="type_name",
        metavar="NAME",
        help=(
            "the writing type to check for (default: the type in project.toml, or "
            f"{FALLBACK_TYPE}). `shannon types` lists them"
        ),
    )
    check.add_argument(
        "--min-truths",
        type=int,
        default=DEFAULT_MIN_TRUTHS,
        metavar="N",
        help=f"the fewest truths a persuasive run needs (default {DEFAULT_MIN_TRUTHS})",
    )

    show = sub.add_parser(
        "show",
        prog="shannon project show",
        description="Print the project's name, version, counts, defaults and every item.",
        help="show what the project holds",
    )
    _add_folder(show)

    init = sub.add_parser(
        "init",
        prog="shannon project init",
        description=(
            "Write starter files: project.toml, truths.md, benefits.md and an example persona, "
            "each with a commented example. Never overwrites a file that exists."
        ),
        help="write starter files for a new project",
    )
    _add_folder(init)


def _add_folder(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--project",
        metavar="DIR",
        default=".",
        help="the project folder (default: the current folder)",
    )


def run(args: argparse.Namespace, out: Callable[[str], None] = print) -> int:
    """Run a parsed ``shannon project`` command and return its exit code."""
    folder = Path(args.project)
    if args.project_command == "init":
        return _init(folder, out)
    try:
        content = load_project(folder)
    except NotADirectoryError as error:
        out(f"Error: {error}.")
        return INCOMPLETE_EXIT_CODE
    if args.project_command == "show":
        for line in describe_project(content):
            out(line)
        return 0
    return _check(content, args.type_name, args.min_truths, out)


def _check(
    content: ProjectContent, type_name: str | None, min_truths: int, out: Callable[[str], None]
) -> int:
    chosen = type_name or content.type or FALLBACK_TYPE
    try:
        problems = check_complete(content, chosen, min_truths)
    except ValueError as error:  # not a writing type; the message lists the types
        out(f"Error: {error}")
        return INCOMPLETE_EXIT_CODE
    if not problems:
        out(f"The project '{content.name}' (version {content.version}) is complete for the "
            f"type {chosen}.")
        return 0
    for problem in problems:
        out(problem)
    count = len(problems)
    out("")
    out(f"The project '{content.name}' is not complete for the type {chosen}: "
        f"{count} problem{'s' if count != 1 else ''}. "
        "Fix them, or run 'shannon project init' to start from example files.")
    return INCOMPLETE_EXIT_CODE


def _init(folder: Path, out: Callable[[str], None]) -> int:
    try:
        written = write_starter(folder)
    except OSError as error:
        out(f"Error: cannot write to {folder}: {error.strerror or error}.")
        return 1
    for item in written:
        out(f"{'created' if item.created else 'kept   '}  {item.path}")
    if any(item.created for item in written):
        out("")
        out("Edit the files, then run 'shannon project check'. The format is in docs/projects.md.")
    else:
        out("")
        out("Every starter file exists already, so nothing was written.")
    return 0


# What `show` and `/project` print --------------------------------------------------------


def describe_project(content: ProjectContent) -> list[str]:
    """The lines ``shannon project show`` and ``/project`` print."""
    lines = [
        f"Project: {content.name}",
        f"Version: {content.version}",
    ]
    if content.root is not None:
        lines.append(f"Folder:  {content.root}")
    lines.append(f"Type:    {content.type or 'not set (outlined)'}")
    chosen = [
        f"{key} = {value}"
        for key, value in content.defaults.to_dict().items()
        if value is not None
    ]
    lines.append(f"Defaults: {', '.join(chosen) if chosen else 'none'}")
    if content.persuasive:
        lines.append(
            "Persuasive settings: "
            + ", ".join(f"{key} = {value}" for key, value in content.persuasive.items())
        )
    lines.append("")
    lines.append(f"Truths: {len(content.truths)}")
    for truth in content.truths:
        source = f" (source: {truth.source})" if truth.source else ""
        lines.append(f"  {truth.id}: {truth.statement}{source}")
    lines.append(f"Benefits: {len(content.benefits)}")
    for benefit in content.benefits:
        lines.append(f"  {benefit.id}: {benefit.statement}")
    lines.append(f"Personas: {len(content.personas)}")
    for persona in content.personas:
        words = len(persona.soul_document.split())
        size = "empty" if not words else f"{words} word{'s' if words != 1 else ''}"
        lines.append(f"  {persona.id}: {persona.name} ({size})")
    if content.problems:
        lines.append("")
        lines.append(f"Problems in the files ({len(content.problems)}):")
        lines.extend(f"  {problem}" for problem in content.problems)
    return lines
