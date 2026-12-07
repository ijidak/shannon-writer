"""The faults a component reports by raising.

The specification's Table 5 lists the faults of a run and what the Controller does about each.
A component that cannot do its job raises one of these, and the Controller decides whether to
retry, re-plan, redraft, or end the run. They carry a message for the report and nothing else.
"""

from __future__ import annotations


class Fault(Exception):
    """Base class: a component could not do what it was asked."""


class PlanningFault(Fault):
    """The Planner could not produce a valid plan.

    ``missing`` names the answers of PL-1 that the brief lacks and that could not be derived
    (``"overall_thought"``, ``"reader_goal"``), or is empty when the outline is what failed.
    """

    def __init__(self, message: str, missing: tuple[str, ...] = ()) -> None:
        super().__init__(message)
        self.missing = tuple(missing)


class HeadingFault(Fault):
    """The Segmenter found that a text's title or headings do not match the outline.

    ``faults`` holds one line per problem, each naming the heading: a missing title, a missing
    heading, an extra heading, a heading out of order. The Drafter accepts these lines as
    feedback when the Controller asks for the draft again.
    """

    def __init__(self, faults: tuple[str, ...]) -> None:
        super().__init__("; ".join(faults))
        self.faults = tuple(faults)


class ScoringFault(Fault):
    """A scorer did not answer, or its answer failed validation (GL-3, IF-1)."""


class WritingFault(Fault):
    """A generating component (Planner, Drafter, Stitcher, Humanizer) got no usable text."""
