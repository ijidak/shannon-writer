"""Putting a run together: the real components built from the settings, and the report.

Every part of the harness exists on its own in ``core``, ``models`` and ``modes``. This package
connects them, without a screen:

- :mod:`~shannon_writer.runner.assemble`: ``build_components(settings, cache_path)`` builds the
  writer for each role, the scoring model, the Planner, the Drafter, the Measurer and the
  Finalizer, and hands them to a ``Controller``. It also counts the requests and tokens each
  model used and turns a model's failure into a plain sentence.
- :mod:`~shannon_writer.runner.report`: ``report.md`` for a person, the one-sentence meaning of
  each outcome, and the bar chart of signal per paragraph.

The interactive harness (``shannon_writer.tui``) and ``shannon run`` both sit on top of it.
ADR 0014 records the choices.
"""

from shannon_writer.runner.assemble import (
    Components,
    ModelUsage,
    SetupProblem,
    TrackedWriter,
    build_components,
    explain_failure,
)
from shannon_writer.runner.report import (
    OUTCOME_MEANING,
    exit_code,
    outcome_line,
    render_report,
    signal_chart,
)

__all__ = [
    "OUTCOME_MEANING",
    "Components",
    "ModelUsage",
    "SetupProblem",
    "TrackedWriter",
    "build_components",
    "exit_code",
    "explain_failure",
    "outcome_line",
    "render_report",
    "signal_chart",
]
