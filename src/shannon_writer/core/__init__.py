"""The core of the harness: the shared data model and the deterministic components.

This package holds the types every other part of the program passes around, and one interface
per component. Import them from here::

    from shannon_writer.core import Brief, Outline, Structure, Measurement, Parameters

Modules:

- ``brief``: the brief and its ``brief.toml`` file.
- ``outline``: the metric, the outline and the plan.
- ``structure``: sentences, paragraphs, the structure, its four editing operations, its
  invariant check, its equality test and its stable hash.
- ``measurement``: the derived quantities of the specification's Section 4.5, the measurement
  and the pair table.
- ``parameters``: the parameters of the specification's Table 2.
- ``record``: operations, pass records and the report.
- ``interfaces``: one ``typing.Protocol`` per component.
- ``errors``: the faults a component raises.
- ``segmenter``: ``MarkdownSegmenter``, the Segmenter: text to structure and back (ME-1).
- ``jsonio``: saving any of the types to JSON and loading it back.

The Segmenter, the Restructurer and the Controller, the deterministic components of the
specification, also live in this package.
"""

from shannon_writer.core.brief import Brief, BriefHeading, BriefKeyPoint, Origin
from shannon_writer.core.errors import (
    Fault,
    HeadingFault,
    PlanningFault,
    ScoringFault,
    WritingFault,
)
from shannon_writer.core.interfaces import (
    DisjointednessScorer,
    Drafter,
    Humanizer,
    Measurer,
    Planner,
    Restructurer,
    Segmenter,
    Stitcher,
    UtilityScorer,
)
from shannon_writer.core.jsonio import JsonRecord
from shannon_writer.core.measurement import Measurement, PairTable
from shannon_writer.core.outline import (
    ILLUSTRATIVE_SCALE,
    UTILITY_SCALE,
    KeyPoint,
    Metric,
    Outline,
    OutlineSection,
    Plan,
    ScalePoint,
)
from shannon_writer.core.parameters import Parameters
from shannon_writer.core.record import Operation, OperationKind, Outcome, PassRecord, Report
from shannon_writer.core.segmenter import MarkdownSegmenter
from shannon_writer.core.structure import (
    Paragraph,
    ParagraphKind,
    Reason,
    Sentence,
    Structure,
    StructureError,
    UtilityScore,
)

__all__ = [
    "ILLUSTRATIVE_SCALE",
    "UTILITY_SCALE",
    "Brief",
    "BriefHeading",
    "BriefKeyPoint",
    "DisjointednessScorer",
    "Drafter",
    "Fault",
    "HeadingFault",
    "Humanizer",
    "JsonRecord",
    "KeyPoint",
    "MarkdownSegmenter",
    "Measurement",
    "Measurer",
    "Metric",
    "Operation",
    "OperationKind",
    "Origin",
    "Outcome",
    "Outline",
    "OutlineSection",
    "PairTable",
    "Paragraph",
    "ParagraphKind",
    "Parameters",
    "PassRecord",
    "Plan",
    "Planner",
    "PlanningFault",
    "Reason",
    "Report",
    "Restructurer",
    "ScalePoint",
    "ScoringFault",
    "Segmenter",
    "Sentence",
    "Stitcher",
    "Structure",
    "StructureError",
    "UtilityScore",
    "UtilityScorer",
    "WritingFault",
]
