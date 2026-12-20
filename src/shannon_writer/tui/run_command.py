"""``shannon run``: write a piece from a brief without the interactive screen.

It drives the same Session as the harness, with ``/run``, and prints what the Session shows as
plain lines (:class:`~shannon_writer.tui.output.PlainOutput`), so the output can be read in a
terminal or sent to a file::

    shannon run                       # brief.toml in the current folder
    shannon run --brief notes/brief.toml --yes
    shannon run --review              # have the second writer review this run (ADR 0017)
    shannon run --type outlined       # the writing type (ADR 0021); `shannon types` lists them

The outline is shown and the program asks "Approve this outline? (yes / edit / re-plan)" on
standard input; ``--yes`` approves it, and the answers the Planner worked out, without asking.
``final.md`` and ``report.md`` go into the project folder and the run's record under
``.shannon/runs/``.

The exit code is 0 when the run ended as Converged or Bounded, 1 for Partial, and 2 for
Rejected or when no run was made (no brief, settings that do not load, a missing key, an outline
that was not approved).

The writing type is chosen first, before anything else happens: ``--type``, else the ``type``
key of ``project.toml`` in the project folder, else ``outlined``. Each type may add options of
its own; they are shown under their own heading in ``--help`` and reach the type's run function
as its options. Everything above describes the ``outlined`` type, which is what the program has
always done.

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
from shannon_writer.writing_types import (
    REGISTRY,
    OptionAdder,
    TypeChoice,
    TypeChoiceError,
    TypeSource,
    choose_type,
)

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
        "--type",
        metavar="NAME",
        dest="writing_type",
        default=None,
        help="the writing type, which decides how the draft is written (default: the type key "
        "of project.toml in the project folder, else outlined). `shannon types` lists them",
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
    type_options: dict[str, tuple[argparse.Action, ...]] = {}
    for wtype in REGISTRY:
        if wtype.add_options is not None:
            adder = OptionAdder(parser.add_argument_group(f"options for --type {wtype.name}"))
            wtype.add_options(adder)
            type_options[wtype.name] = tuple(adder.actions)
    parser.set_defaults(**{TYPE_OPTIONS: type_options})
    parser.epilog = (
        "Exit code: 0 for Converged or Bounded, 1 for Partial, 2 for Rejected or when no run "
        "was made. Ctrl-C stops the run after its current step and keeps the record."
    )


TYPE_OPTIONS = "_type_options"
"""Where the parser keeps which options belong to which type: ``{type name: actions}``."""


def options_for(args: argparse.Namespace, choice: TypeChoice) -> dict[str, object]:
    """The options given for the chosen type, keyed by ``dest``.

    Raises ``TypeChoiceError`` when an option of another type was given.
    """
    by_type: dict[str, tuple[argparse.Action, ...]] = getattr(args, TYPE_OPTIONS, {})
    for name, actions in by_type.items():
        if name == choice.name:
            continue
        for action in actions:
            if getattr(args, action.dest, action.default) != action.default:
                flag = action.option_strings[0] if action.option_strings else action.dest
                raise TypeChoiceError(
                    f"{flag} is an option of --type {name}, and this run's type is "
                    f"{choice.describe()}."
                )
    return {
        action.dest: getattr(args, action.dest, action.default)
        for action in by_type.get(choice.name, ())
    }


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
    try:  # the type comes first (WT-1)
        choice = choose_type(REGISTRY, root, getattr(args, "writing_type", None), "--type")
        options = options_for(args, choice)
    except TypeChoiceError as problem:
        out.write(str(problem))
        return NO_RUN_EXIT_CODE
    wtype = choice.type
    problem = wtype.check_inputs(project) if wtype.check_inputs is not None else None
    if problem is not None:
        out.write(problem)
        return NO_RUN_EXIT_CODE

    session = Session(
        project,
        output=out,
        threaded=True,
        assume_yes=args.yes,
        interactive=False,
        review=getattr(args, "review", None),
        type_choice=choice,
        type_options=options,
        read_line=read_line,
    )
    try:
        settings = refresh_models(session)
        if settings is None:  # the settings do not load; it has said why
            return NO_RUN_EXIT_CODE
        models = session.models
        if choice.source is not TypeSource.DEFAULT:
            out.write(f"Writing type: {choice.describe()}")
        for line in wtype.input_lines(project) if wtype.input_lines is not None else ():
            out.write(line)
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
