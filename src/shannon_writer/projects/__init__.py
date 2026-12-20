"""Projects: the corpus of truths, benefits and personas a persuasive run writes from.

A Project is prepared in advance, so that a run needs nothing from a person (PJ-4). It is the
project folder the harness already has; the corpus is a few files at the top of it. This package
reads those files into one snapshot that cannot change (``load_project``), checks it for
completeness (``check_complete``) and holds the ``shannon project`` commands. It calls no model
and never writes to the corpus, except ``shannon project init``. See ``docs/projects.md``.
"""

from __future__ import annotations

from shannon_writer.projects.check import DEFAULT_MIN_TRUTHS, TYPES, check_complete
from shannon_writer.projects.loader import load_project
from shannon_writer.projects.model import (
    Benefit,
    Defaults,
    Persona,
    Problem,
    ProjectContent,
    Truth,
)

__all__ = [
    "DEFAULT_MIN_TRUTHS",
    "TYPES",
    "Benefit",
    "Defaults",
    "Persona",
    "Problem",
    "ProjectContent",
    "Truth",
    "check_complete",
    "load_project",
]
