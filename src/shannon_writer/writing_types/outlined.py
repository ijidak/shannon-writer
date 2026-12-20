"""The writing type ``outlined``: what the program has always done (WT-3).

Its drafting flow is the base specification's Planning followed by Initial draft: the brief is
completed, an outline is built and approved, and the draft is written in one request. The edit
loop and the final draft follow. It needs no project corpus: its input is the brief.

The run function is :meth:`Writing.run <shannon_writer.tui.writing.Writing.run>`, unchanged, so
an outlined run behaves, writes its files and keeps its record exactly as before types existed
(WT-6). The one addition is that ``run.json`` records ``"type": "outlined"``, which the
Controller writes (ADR 0021).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from shannon_writer.writing_types.base import RunContext, WritingType

if TYPE_CHECKING:
    from shannon_writer.core.record import Outcome
    from shannon_writer.tui.project import Project

NAME = "outlined"


def run(context: RunContext) -> Outcome | None:
    """``/run`` as it has always been. It goes on in the session (the approval question, then the
    run in the session's long work) and sets the exit code itself, so it returns None."""
    context.session.writing.run()
    return None


def check_inputs(project: Project) -> str | None:
    """``shannon run`` needs a brief file (in the harness the interview can write one)."""
    if project.brief_path.is_file():
        return None
    return (
        f"There is no brief at {project.brief_path}. Write one (the README shows the "
        "format), or type `shannon` and describe the piece."
    )


def input_lines(project: Project) -> list[str]:
    return [f"Brief: {project.brief_path}"]


WRITING_TYPE = WritingType(
    name=NAME,
    description=(
        "Plan an outline from a brief, draft it in one request, then edit and finalize it "
        "(the default)"
    ),
    requires="no project corpus: a brief (brief.toml, or the interview in the harness)",
    run=run,
    check_inputs=check_inputs,
    input_lines=input_lines,
)
