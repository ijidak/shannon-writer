"""``shannon run``: write a piece from a brief without the interactive screen.

It drives the same Session as the harness, with ``/run``, and prints what the Session shows as
plain lines (:class:`~shannon_writer.tui.output.PlainOutput`), so the output can be read in a
terminal or sent to a file::

    shannon run                       # brief.toml in the current folder
    shannon run --brief notes/brief.toml --yes
    shannon run --review              # have the second writer review this run (ADR 0017)

The outline is shown and the program asks "Approve this outline? (yes / edit / re-plan)" on
standard input; ``--yes`` approves it, and the answers the Planner worked out, without asking.
``final.md`` and ``report.md`` go into the project folder and the run's record under
``.shannon/runs/``.

The exit code is 0 when the run ended as Converged or Bounded, 1 for Partial, and 2 for
Rejected or when no run was made (no brief, settings that do not load, a missing key, an outline
that was not approved).

Ctrl-C asks the run to stop after its current step: the record is completed and, if anything
had been measured, the text as it stood is delivered. Ctrl-C a second time quits at once.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
from pathlib import Path

from shannon_writer.tui.output import Output, PlainOutput
from shannon_writer.tui.project import Project
from shannon_writer.tui.session import Session
from shannon_writer.tui.settings_commands import refresh_models, review_status

NO_RUN_EXIT_CODE = 2
INTERRUPTED_EXIT_CODE = 130
WAIT_STEP = 0.1


def configure_run_parser(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--brief",
        metavar="FILE",
        default=None,
        help="the brief to write from, a TOML file (default: brief.toml in the project folder). "
        "Answers the planner works out are written back to it, marked derived",
    )
    parser.add_argument(
        "--project",
        metavar="DIR",
        default=None,
        help="the project folder, where final.md, report.md and .shannon/ go (default: the "
        "current folder)",
    )
    parser.add_argument(
        "-y",
        "--yes",
        action="store_true",
        help="approve the outline, and the answers the planner worked out, without asking",
    )
    review = parser.add_mutually_exclusive_group()
    review.add_argument(
        "--review",
        dest="review",
        action="store_true",
        default=None,
        help="have the second writer review the outline and the draft (the stages review.stages "
        "names) for this run, whatever review.enabled says. Needs writers.secondary",
    )
    review.add_argument(
        "--no-review",
        dest="review",
        action="store_false",
        help="run without review, whatever review.enabled says",
    )
    parser.epilog = (
        "Exit code: 0 for Converged or Bounded, 1 for Partial, 2 for Rejected or when no run "
        "was made. Ctrl-C stops the run after its current step and keeps the record."
    )


def run(
    args: argparse.Namespace,
    *,
    output: Output | None = None,
    read_line: Callable[[], str] | None = None,
) -> int:
    """Run the command and return its exit code.

    ``read_line`` reads one answer to a question (default: a line of standard input).
    """
    out = output if output is not None else PlainOutput()
    read_line = read_line if read_line is not None else input
    root = Path(args.project).expanduser() if args.project else Path.cwd()
    if not root.is_dir():
        out.write(f"The project folder {root} does not exist.")
        return NO_RUN_EXIT_CODE
    project = Project.at(root, args.brief)
    if not project.brief_path.is_file():
        out.write(
            f"There is no brief at {project.brief_path}. Write one (the README shows the "
            "format), or type `shannon` and describe the piece."
        )
        return NO_RUN_EXIT_CODE

    session = Session(
        project,
        output=out,
        threaded=True,
        assume_yes=args.yes,
        interactive=False,
        review=getattr(args, "review", None),
    )
    try:
        settings = refresh_models(session)
        if settings is None:  # the settings do not load; it has said why
            return NO_RUN_EXIT_CODE
        models = session.models
        out.write(f"Brief: {project.brief_path}")
        out.write(f"Writers: {models.writers_label}. Scoring model: {models.scorer_label}.")
        if settings.writers.secondary is not None or settings.review.enabled or session.review:
            out.write(review_status(settings, session.review))
        session.handle("/run")
        while True:
            if not _wait(session):
                return INTERRUPTED_EXIT_CODE
            if session.question is None:
                break
            try:
                answer = read_line()
            except EOFError:
                out.write(
                    "No answer was given, so nothing more was done. Pass --yes to approve "
                    "without asking."
                )
                return NO_RUN_EXIT_CODE
            except KeyboardInterrupt:
                out.write("Stopped.")
                return INTERRUPTED_EXIT_CODE
            session.handle(answer)
        code = session.writing.exit_code
        return NO_RUN_EXIT_CODE if code is None else code
    finally:
        if not session.busy:
            session.close()


def _wait(session: Session) -> bool:
    """Wait for the work to finish. Ctrl-C once asks it to stop; twice gives up (False)."""
    asked = False
    while session.busy:
        try:
            session.wait(WAIT_STEP)
        except KeyboardInterrupt:
            if asked:
                session.output.write("Quitting now. The record of the run may be incomplete.")
                return False
            asked = True
            session.cancel()
            session.output.write("Press Ctrl-C again to quit without waiting.")
    return True
