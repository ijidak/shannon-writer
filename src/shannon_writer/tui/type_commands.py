"""/type and /run: the writing type in the harness (ADR 0021).

``/type`` shows the type the next run will have and where it comes from; ``/type NAME`` sets it
for the session. ``/run`` fixes the type before anything else happens (WT-1), then hands the run
to the type's run function. For ``outlined`` that is ``Writing.run``, exactly as before.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from shannon_writer.writing_types import (
    REGISTRY,
    RunContext,
    TypeChoice,
    TypeChoiceError,
    TypeSource,
    choose_type,
)

if TYPE_CHECKING:
    from shannon_writer.tui.session import Session

NO_RUN_EXIT_CODE = 2


def session_type(session: Session) -> TypeChoice:
    """The type the session's next run will have: the one set for the session (``/type``, or
    ``shannon run`` once it has chosen), else project.toml's, else ``outlined``. Raises
    ``TypeChoiceError``."""
    if session.type_choice is not None:
        return session.type_choice
    return choose_type(REGISTRY, session.project.root)


def describe_session_type(session: Session) -> str:
    """For /status: the type and where it comes from, or why it cannot be worked out."""
    try:
        return session_type(session).describe()
    except TypeChoiceError as problem:
        return f"unknown: {problem}"


OUTLINED = "outlined"


def other_type_in_use(session: Session, command: str) -> bool:
    """For a command that belongs to the ``outlined`` type (``/brief``, ``/plan``, ``/draft``,
    ``/edit``, ``/final``, and describing a piece in plain words): when the session's type is
    another one, say so in one line, point to ``/run``, and return True. With ``outlined``, or
    when the type cannot be worked out (the command then behaves as it always did), say nothing
    and return False."""
    try:
        name = session_type(session).name
    except TypeChoiceError:
        return False
    if name == OUTLINED:
        return False
    session.output.write(
        f"{command} belongs to the outlined type, and the writing type here is {name}. "
        f"Type /run to write with {name}, or /type {OUTLINED} to switch to it."
    )
    return True


def type_command(session: Session, args: str) -> None:
    out = session.output
    name = args.strip()
    if name:
        try:
            wtype = REGISTRY.get(name)
        except TypeChoiceError as problem:
            out.write(str(problem))
            return
        session.type_choice = TypeChoice(wtype, TypeSource.GIVEN, "/type")
        session.type_options = {}
        out.write(f"The writing type is now {wtype.name} for this session. The next /run uses it.")
        return
    try:
        choice = session_type(session)
    except TypeChoiceError as problem:
        out.write(str(problem))
    else:
        out.write(f"Writing type: {choice.describe()}. {choice.type.description}.")
        out.write(f"It needs {choice.type.requires}.")
    out.write(f"The types are: {', '.join(REGISTRY.names())}. /type NAME chooses one.")


def run_command(session: Session, args: str) -> None:
    """``/run``: fix the type (WT-1), then run it."""
    try:
        choice = session_type(session)
    except TypeChoiceError as problem:
        session.writing.exit_code = NO_RUN_EXIT_CODE
        session.output.write(str(problem))
        return
    context = RunContext(session, choice.type, dict(session.type_options))
    outcome = choice.type.run(context)
    if outcome is not None:
        context.finish(outcome)


HANDLERS = {
    "type": type_command,
    "run": run_command,
}
