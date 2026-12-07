"""Run records for the conformance tests, written by the real Controller with scripted parts.

Import this module from a test with ``import conformance_runs as runs``. Nothing here calls a
model.

``worked_run`` is the specification's worked example (Section 9.2) as a real draft: Markdown
that the real Segmenter cuts into the title, two headings and paragraphs A to G, scored with the
invented scores of ``tests/worked_example.py``. Its one reshuffle reorders, prunes (a repeat
among the noise), splits and merges, so every check has something to look at. ``fake_run`` runs
the small piece of ``tests/controller_fakes.py`` with any part replaced. Both finalize with
``CheckingFinalizer``, which notes a failed final check as the real Finalizer does.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import controller_fakes as fakes
import worked_example
from shannon_writer.core import (
    Brief,
    BriefHeading,
    BriefKeyPoint,
    Measurement,
    PairTable,
    Paragraph,
    ParagraphKind,
    Parameters,
    Plan,
    Reason,
    Sentence,
    Structure,
    UtilityScore,
)
from shannon_writer.core.controller import Controller, RunResult
from shannon_writer.modes.finalize import measured_faults
from shannon_writer.modes.planner import check_outline

_SENTENCE = re.compile(r"^Sentence (\d+) of paragraph ([A-G]) says something\.$")


def worked_draft() -> str:
    """The worked example's draft as Markdown. A sentence names its paragraph and number; it
    does not end on the letter, which the Segmenter would read as an initial (ADR 0007)."""
    blocks = [f"# {worked_example.TITLE}", f"## {worked_example.HEADINGS[0]}"]

    def body(letter: str) -> str:
        count = len(worked_example.UTILITIES[letter])
        return " ".join(
            f"Sentence {n} of paragraph {letter} says something." for n in range(1, count + 1)
        )

    blocks += [body(letter) for letter in "ABCDE"]
    blocks.append(f"## {worked_example.HEADINGS[1]}")
    blocks += [body(letter) for letter in "FG"]
    return "\n\n".join(blocks) + "\n"


def label(sentence: Sentence) -> str | None:
    """The worked example's name for a sentence (``B3``), read from its text."""
    match = _SENTENCE.match(sentence.text)
    return None if match is None else f"{match.group(2)}{match.group(1)}"


class WorkedMeasurer:
    """Scores the worked draft by what each sentence says, whatever identifiers the Segmenter
    gave it: the utilities of the specification's Table 7 and the links of its Table 8."""

    def __init__(self, parameters: Parameters | None = None) -> None:
        self.parameters = parameters or Parameters()

    def name(self, structure: Structure, paragraph: Paragraph) -> str:
        """The name ``worked_link`` knows a paragraph by: ``A``, ``C+D``, ``B.1``, ``h2``."""
        if paragraph.kind is ParagraphKind.TITLE:
            return "title"
        if paragraph.kind is ParagraphKind.HEADING:
            return "h1" if structure.text_of(paragraph) == worked_example.HEADINGS[0] else "h2"
        labels = [label(s) for s in structure.sentences_of(paragraph)]
        letters = [name[0] for name in labels]
        if set(letters) == {"B"} and ("B1" in labels) != ("B5" in labels):
            return "B.1" if "B1" in labels else "B.2"
        return letters[0] if letters[0] == letters[-1] else f"{letters[0]}+{letters[-1]}"

    def link(self, structure: Structure, first: Paragraph, second: Paragraph) -> float:
        from test_core_controller import worked_link

        return worked_link(self.name(structure, first), self.name(structure, second))

    def measure(self, structure, brief, outline):
        ids = {label(s): s.id for s in structure.sentences if label(s)}
        scores: dict[str, UtilityScore] = {}
        for sentence in structure.sentences:
            name = label(sentence)
            if name is None:
                scores[sentence.id] = UtilityScore(1, Reason.SIGNAL)
                continue
            utility = worked_example.UTILITIES[name[0]][int(name[1:]) - 1]
            score = worked_example._score(name, utility)
            if score.repeats is not None:
                score = replace(score, repeats=ids[score.repeats])
            scores[sentence.id] = score
        paragraphs = structure.paragraphs
        links = {paragraphs[0].id: 1.0}
        for before, after in zip(paragraphs, paragraphs[1:], strict=False):
            links[after.id] = self.link(structure, before, after)
        return Measurement.of(structure.with_scores(scores, links), outline, self.parameters)

    def pair_table(self, structure, brief):
        return PairTable(
            {
                (a, b): self.link(structure, structure.paragraph(a), structure.paragraph(b))
                for a, b in PairTable.required_pairs(structure)
            }
        )


class CheckingFinalizer(fakes.FakeFinalizer):
    """``FakeFinalizer`` with the real one's final check: the edited work, written out as it
    stands, is checked against its own measurement (FD-4, ADR 0013). A work still holding noise
    fails "at most nu_max noise sentences", and the fallback is noted as the real Finalizer
    notes it."""

    def __init__(self, parameters: Parameters | None = None, **options: Any) -> None:
        super().__init__(**options)
        self.parameters = parameters or Parameters()

    def __call__(self, structure, measurement, brief, outline):
        answer = super().__call__(structure, measurement, brief, outline)
        faults = measured_faults(measurement, measurement, self.parameters)
        if not faults:
            return answer
        note = (
            "No humanized text passed the final check in 3 attempt(s); the stitched text was "
            "delivered instead (FD-4). The stitched text also falls outside the final check's "
            f"tolerance: {'; '.join(faults)}."
        )
        return answer._replace(notes=(*answer.notes, note))


def worked_plan() -> Plan:
    outline = worked_example.outline()
    headings = tuple(
        BriefHeading(section.heading, tuple(BriefKeyPoint(p.statement) for p in section.key_points))
        for section in outline.sections[1:]
    )
    brief = Brief(
        overall_thought="The service pays for itself.",
        reader_goal="Save money.",
        headings=headings,
    )
    return Plan(brief, worked_example.outline())


def worked_run(folder: Path, **parts: Any) -> RunResult:
    """The worked example, run to Converged after one reshuffle; ``parts`` replace components."""
    parts.setdefault("planner", fakes.ScriptedPlanner(worked_plan()))
    parts.setdefault("drafter", fakes.ScriptedDrafter([worked_draft()]))
    parts.setdefault("measurer", WorkedMeasurer())
    parts.setdefault("finalizer", CheckingFinalizer(parts.get("parameters")))
    parts.setdefault("outline_check", check_outline)
    return Controller(**parts).run(worked_plan().brief, folder)


def fake_run(folder: Path, *, should_cancel: Callable[[], bool] | None = None, **parts: Any):
    """The small piece of ``controller_fakes``, with any component replaced by name."""
    parts.setdefault("planner", fakes.ScriptedPlanner())
    parts.setdefault("drafter", fakes.ScriptedDrafter())
    parts.setdefault("measurer", fakes.ScriptedMeasurer(parts.get("parameters")))
    parts.setdefault("finalizer", CheckingFinalizer(parts.get("parameters")))
    parts.setdefault("outline_check", check_outline)
    return Controller(**parts).run(fakes.brief(), folder, should_cancel=should_cancel)


# ---------------------------------------------------------------------- editing a record


def read(folder: Path, name: str) -> Any:
    return json.loads((folder / name).read_text(encoding="utf-8"))


def write(folder: Path, name: str, data: Any) -> None:
    (folder / name).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def edit(folder: Path, name: str, change: Callable[[Any], Any]) -> None:
    """Read one JSON file of the record, let ``change`` edit it in place, and write it back."""
    data = read(folder, name)
    result = change(data)
    write(folder, name, data if result is None else result)


def edit_pass(folder: Path, number: int, change: Callable[[dict], Any]) -> None:
    """Edit a pass record the same way in its pass file and in the report's copy of it, so the
    record stays consistent with itself and only the edit is wrong."""
    edit(folder, f"passes/pass-{number:03d}.json", change)
    edit(folder, "report.json", lambda report: change(report["passes"][number - 1]))


def rename(data: Any, old: str, new: str) -> Any:
    """Every string equal to ``old`` (dictionary keys too) replaced by ``new``."""
    if isinstance(data, dict):
        return {(new if k == old else k): rename(v, old, new) for k, v in data.items()}
    if isinstance(data, list):
        return [rename(item, old, new) for item in data]
    return new if data == old else data
