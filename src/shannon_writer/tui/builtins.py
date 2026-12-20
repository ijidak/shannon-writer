"""Handlers for /help, /status, /clear and /quit. The commands that work on the piece are in
:mod:`shannon_writer.tui.writing`, and /config and /model in
:mod:`shannon_writer.tui.settings_commands`."""

from __future__ import annotations

from typing import TYPE_CHECKING

from shannon_writer.tui.type_commands import describe_session_type

if TYPE_CHECKING:
    from shannon_writer.tui.session import Session


def help_command(session: Session, args: str) -> None:
    session.output.table(
        ["Command", "What it does"],
        [(f"/{c.name}", c.summary) for c in session.registry],
        title="Commands",
    )
    session.output.write(
        "Anything that doesn't start with a slash describes what you want written."
    )


def status_command(session: Session, args: str) -> None:
    models = session.models
    session.output.table(
        ["", ""],
        [
            ("Project", f"{session.project.name} ({session.project.root})"),
            ("Primary writer", models.primary_label),
            ("Secondary writer", models.secondary_label),
            ("Scorer", models.scorer_label),
            ("Writing type", describe_session_type(session)),
            ("State", session.state_label),
            *session.writing.status_rows(),
        ],
        title="Status",
    )


def clear_command(session: Session, args: str) -> None:
    session.output.clear()


def quit_command(session: Session, args: str) -> None:
    session.finished = True


def project_command(session: Session, args: str) -> None:
    """Show the same as ``shannon project show``."""
    from shannon_writer.projects.commands import describe_project
    from shannon_writer.projects.loader import load_project

    for line in describe_project(load_project(session.project.root)):
        session.output.write(line)


HANDLERS = {
    "help": help_command,
    "status": status_command,
    "clear": clear_command,
    "quit": quit_command,
    "project": project_command,
}
