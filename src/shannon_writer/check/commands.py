"""The ``shannon check`` command line.

``shannon check [FOLDER] [--json] [--verbose]`` loads a run record, makes every check of the
specification's Table 6 (``shannon_writer.core.conformance``) and prints one line per check:
whether it passed, failed or does not apply, its requirement codes, what it checks, and for a
failure what was expected and what was found.

With no folder it checks the most recent run of the project in the current folder: the newest
folder under ``.shannon/runs/``.

Exit codes: 0 when no check failed, 1 when at least one did, 2 when there was no record to check.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Callable
from pathlib import Path

from shannon_writer.core.conformance import CheckResult, Conformance, Status, check_record
from shannon_writer.core.controller import RUN_FILE
from shannon_writer.tui.project import Project

NO_RECORD_EXIT_CODE = 2

EPILOG = """\
Each line is one check of the specification's Table 6 (Section 9.1), made from the record
alone: no model is called. PASS means the record shows the requirement held, FAIL that it did
not (with what was expected and what was found), and N/A that the run never reached what the
check is about, such as a run Rejected while planning. N/A is not a failure.

The exit code is 0 when no check failed, 1 when one did, and 2 when there was no record.

examples:
  shannon check                                   # the most recent run of this project
  shannon check .shannon/runs/2026-12-07_10-15-00
  shannon check --verbose                         # every finding, and what each check saw
  shannon check --json > conformance.json
"""

_RUN_NAME = re.compile(r"^(\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2})(?:-(\d+))?$")
"""A run folder's name: ``<date>_<time>``, then ``-2``, ``-3`` ... for runs in the same second
(``Project.new_run_dir``)."""

_LABELS = {Status.PASS: "PASS", Status.FAIL: "FAIL", Status.NOT_APPLICABLE: "N/A "}


class NoRecord(Exception):
    """There is no run record where one was looked for."""


def configure_parser(parser: argparse.ArgumentParser) -> None:
    parser.formatter_class = argparse.RawDescriptionHelpFormatter
    parser.epilog = EPILOG
    parser.add_argument(
        "folder",
        nargs="?",
        help="the run's record folder (default: the most recent run under .shannon/runs/)",
    )
    parser.add_argument("--json", action="store_true", help="print the results as JSON")
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="print every finding of a failed check, and what each check looked at",
    )


def record_folder(folder: Path) -> Path:
    """The folder holding ``run.json``: ``folder`` itself, or its one subfolder that holds one.

    Raises ``NoRecord`` otherwise.
    """
    if (folder / RUN_FILE).is_file():
        return folder
    if folder.is_dir():
        inside = [d for d in sorted(folder.iterdir()) if d.is_dir() and (d / RUN_FILE).is_file()]
        if len(inside) == 1:
            return inside[0]
    raise NoRecord(f"{folder} holds no run record ({RUN_FILE} is missing).")


def latest_run(project_root: Path) -> Path:
    """The record folder of the most recent run of the project at ``project_root``.

    Runs live in ``.shannon/runs/<date>_<time>/``. The newest is the one with the latest date
    and time in its name, and the highest ``-N`` among runs started in the same second.
    """
    runs = Project.at(project_root).runs_dir
    if not runs.is_dir():
        raise NoRecord(
            f"There are no runs in {project_root} ({runs} does not exist). Give the folder of "
            "a run, or run 'shannon check' in the project folder."
        )
    dated: list[tuple[str, int, Path]] = []
    for child in runs.iterdir():
        match = _RUN_NAME.match(child.name)
        if child.is_dir() and match:
            dated.append((match.group(1), int(match.group(2) or 1), child))
    if not dated:
        raise NoRecord(f"There are no run folders in {runs}.")
    return record_folder(max(dated)[2])


def run(args: argparse.Namespace, out: Callable[[str], None] = print) -> int:
    """Run ``shannon check``; returns the exit code."""
    try:
        folder = record_folder(Path(args.folder)) if args.folder else latest_run(Path.cwd())
        result = check_record(folder)
    except NoRecord as problem:
        print(f"shannon check: {problem}", file=sys.stderr)
        return NO_RECORD_EXIT_CODE
    except (OSError, ValueError, KeyError, TypeError) as problem:
        print(
            f"shannon check: the record could not be read ({type(problem).__name__}: {problem}).",
            file=sys.stderr,
        )
        return NO_RECORD_EXIT_CODE
    if args.json:
        out(json.dumps(result.to_dict(), indent=2, ensure_ascii=False))
    else:
        for line in render(result, verbose=args.verbose):
            out(line)
    return 0 if result.conforms else 1


def render(result: Conformance, verbose: bool = False) -> list[str]:
    """The lines ``shannon check`` prints: a heading, one line per check, and a total."""
    width = max(len(check.code_text) for check in result.checks)
    lines = [f"Checking the run record in {result.folder}", ""]
    for check in result.checks:
        lines.append(_line(check, width))
        if verbose:
            indent = " " * 6
            lines.append(f"{indent}{check.summary}")
            lines += [f"{indent}- {finding.line()}" for finding in check.findings]
            if check.basis:
                lines.append(f"{indent}Follows {'; '.join(check.basis)}.")
    counts = result.counts()
    lines += [
        "",
        f"{len(result.checks)} checks: {counts['pass']} passed, {counts['fail']} failed, "
        f"{counts['not applicable']} not applicable. "
        + ("The run conforms." if result.conforms else "The run does not conform."),
    ]
    return lines


def _line(check: CheckResult, width: int) -> str:
    head = f"{_LABELS[check.status]}  {check.code_text:<{width}}  {check.title}"
    if check.status is Status.FAIL:
        first = check.findings[0].line()
        more = len(check.findings) - 1
        tail = f" (and {more} more; --verbose lists them)" if more else ""
        return f"{head}: {first}{tail}"
    if check.status is Status.NOT_APPLICABLE:
        return f"{head}: not applicable. {check.summary}"
    return head
