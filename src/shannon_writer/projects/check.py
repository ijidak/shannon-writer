"""Is a project complete for a writing type? (PJ-3)

A completeness check returns one plain line per problem, each naming the file it is about, so
that it can be printed as it is or put in a run's Rejected outcome. No problem means the project
is complete. Nothing here calls a model.
"""

from __future__ import annotations

from collections.abc import Callable

from shannon_writer.projects.model import ProjectContent

DEFAULT_MIN_TRUTHS = 3
"""The specification's n_min (Table 6): the smallest number of truths a persuasive run needs."""


def check_persuasive(content: ProjectContent, min_truths: int = DEFAULT_MIN_TRUTHS) -> list[str]:
    """The problems that stop a persuasive run: IN-1 to IN-4 and PJ-5 (Table 5)."""
    problems = [str(p) for p in content.problems]

    if len(content.truths) < min_truths:
        found = len(content.truths)
        problems.append(
            f"truths.md: {_count(found, 'truth')} found, and a persuasive run needs at least "
            f"{min_truths}"
            + ("" if "truths.md" in content.files_found else " (the file is missing)")
        )
    if not content.benefits:
        problems.append(
            "benefits.md: no benefit found, and a persuasive run needs at least 1"
            + ("" if "benefits.md" in content.files_found else " (the file is missing)")
        )
    if not content.personas:
        problems.append(
            "personas/: no persona found, and a persuasive run needs at least 1 "
            "(one file per persona, such as personas/analyst.md)"
        )
    for persona in content.personas:
        if not persona.soul_document.strip():
            problems.append(f"personas/{persona.id}.md: the soul document is empty")

    defaults = content.defaults
    if defaults.persona is not None and content.persona(defaults.persona) is None:
        known = [p.id for p in content.personas]
        problems.append(_unknown("persona", "personas", defaults.persona, known))
    if defaults.benefit is not None and content.benefit(defaults.benefit) is None:
        known = [b.id for b in content.benefits]
        problems.append(_unknown("benefit", "benefits", defaults.benefit, known))
    if defaults.starting_truth is not None and content.truth(defaults.starting_truth) is None:
        problems.append(
            _unknown(
                "starting_truth", "truths", defaults.starting_truth, [t.id for t in content.truths]
            )
        )
    if defaults.length is not None and defaults.length < 1:
        problems.append(
            f"project.toml: defaults.length is {defaults.length}, and it must be at least 1"
        )
    return problems


def check_outlined(content: ProjectContent, min_truths: int = DEFAULT_MIN_TRUTHS) -> list[str]:
    """The ``outlined`` type requires no project (WT-3), so nothing can be missing."""
    return []


CHECKS: dict[str, Callable[[ProjectContent, int], list[str]]] = {
    "outlined": check_outlined,
    "persuasive": check_persuasive,
}
"""The completeness check of each writing type that has one. The type names themselves come from
the registry of writing types (``shannon_writer.writing_types.REGISTRY``); a registered type
with no entry here needs nothing from a project."""


def check_complete(
    content: ProjectContent, type_name: str, min_truths: int = DEFAULT_MIN_TRUTHS
) -> list[str]:
    """One line per problem that makes ``content`` incomplete for ``type_name``; empty if complete.

    ``min_truths`` is the fewest truths the type needs (the specification's n_min). Raises
    ``UnknownTypeError`` (a ``ValueError``), which lists the types, for a name that is not a
    registered writing type.
    """
    from shannon_writer.writing_types import REGISTRY

    check = CHECKS.get(REGISTRY.get(type_name).name)
    return [] if check is None else check(content, min_truths)


def _count(n: int, noun: str) -> str:
    return f"{n} {noun}" if n == 1 else f"{n} {noun}s"


def _unknown(kind: str, plural: str, value: str, known: list[str]) -> str:
    options = ", ".join(known) if known else "none exist"
    return (
        f"project.toml: defaults.{kind} is '{value}', which is not one of the {plural} ({options})"
    )
