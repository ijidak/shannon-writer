"""The writing type ``persuasive``, registered before its flow is built.

The persuasive flow (``shannon_writer.persuasive``) is being built in parts. Its name is
registered now so that there is one list of writing types: ``shannon types`` shows it,
``shannon project check`` can check a project for it, and a project.toml may name it. Running it
says "not built yet" and makes no run (exit code 2), before any request to a model, as a command
listed before its code exists does (``cli.not_built_yet``).

When the flow is built, its own module takes this one's place in ``BUILTIN_TYPES``.
"""

from __future__ import annotations

from shannon_writer.writing_types.base import RunContext, WritingType

NAME = "persuasive"
NOT_BUILT = "The persuasive writing type is not built yet, so nothing was run."
NO_RUN_EXIT_CODE = 2


def run(context: RunContext) -> None:
    context.output.write(NOT_BUILT)
    context.session.writing.exit_code = NO_RUN_EXIT_CODE
    return None


WRITING_TYPE = WritingType(
    name=NAME,
    description=(
        "A Writer and a simulated Reader agree on a thesis, then the Writer answers the "
        "Reader's questions one segment at a time (not built yet)"
    ),
    requires=(
        "a project: truths.md (at least 3 truths), benefits.md (at least 1 benefit) and "
        "personas/<id>.md (at least 1 persona with a soul document)"
    ),
    run=run,
)
