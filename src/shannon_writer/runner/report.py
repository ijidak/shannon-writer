"""The report a person reads: ``report.md``, the meaning of each outcome, and the signal chart.

``report.json`` in the run's folder is the Controller's record (FD-5) and is for programs.
``render_report`` writes the same facts for a person, as Markdown: the outcome and what it
means, the final scores, the paragraphs outside the preferred bands, what each pass did, the
signal of each paragraph before and after (the specification's Figure 4, as text), and how many
requests and tokens each model used, and, when a second writer reviewed the work, which
stages it reviewed and what it said (ADR 0017).

Everything here is a pure function of a ``RunResult`` and the usage figures. Nothing depends on
the clock, so the same run always gives the same report.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from shannon_writer.core.controller import RunResult, operation_counts
from shannon_writer.core.measurement import Measurement
from shannon_writer.core.parameters import Parameters
from shannon_writer.core.record import Outcome
from shannon_writer.modes.review import REVIEW_DIR, ReviewLog
from shannon_writer.runner.assemble import NO_REVIEWER_NOTE, ModelUsage

__all__ = [
    "OUTCOME_MEANING",
    "exit_code",
    "outcome_line",
    "render_report",
    "signal_chart",
]

OUTCOME_MEANING: dict[Outcome, str] = {
    Outcome.CONVERGED: (
        "the edit loop reached stability, so another pass would not have changed the work."
    ),
    Outcome.BOUNDED: (
        "the edit loop stopped at its limit before the work was stable, and the best version "
        "it had was delivered."
    ),
    Outcome.PARTIAL: (
        "a fault got in the way: the run stopped early or left a key point out, and the text "
        "delivered is built from the last version that was measured."
    ),
    Outcome.REJECTED: "no text was produced.",
}
"""One sentence per outcome (specification Section 8), to follow the outcome's name."""

EXIT_CODES: dict[Outcome, int] = {
    Outcome.CONVERGED: 0,
    Outcome.BOUNDED: 0,
    Outcome.PARTIAL: 1,
    Outcome.REJECTED: 2,
}

CHART_WIDTH = 32
SNIPPET_WORDS = 10


def outcome_line(outcome: Outcome) -> str:
    """The outcome with one sentence saying what it means: ``Converged: the edit loop ...``."""
    return f"{outcome.value.capitalize()}: {OUTCOME_MEANING[outcome]}"


def exit_code(outcome: Outcome) -> int:
    """The exit code of ``shannon run``: 0 Converged or Bounded, 1 Partial, 2 Rejected."""
    return EXIT_CODES[outcome]


# ====================================================================== the chart


def _number(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".") if value != int(value) else str(int(value))


def _chart_block(title: str, measurement: Measurement, scale: float, label_width: int) -> list[str]:
    band = measurement.signal_band
    lines = [title]
    for paragraph, value in measurement.paragraph_signal.items():
        bar = "#" * max(0, round(value * scale))
        mark = ""
        if band is not None and value < band[0]:
            mark = "  (below the band)"
        elif band is not None and value > band[1]:
            mark = "  (above the band)"
        lines.append(f"  {paragraph:<{label_width}}  {bar} {_number(value)}{mark}".rstrip())
    if not measurement.paragraph_signal:
        lines.append("  (no body paragraphs)")
    if band is None:
        lines.append("  no signal band: fewer than three body paragraphs")
    else:
        lines.append(f"  signal band: {_number(band[0])} to {_number(band[1])}")
    return lines


def signal_chart(
    before: Measurement,
    after: Measurement,
    *,
    before_title: str = "Draft",
    after_title: str = "After the edit loop",
    width: int = CHART_WIDTH,
) -> str:
    """The signal of each body paragraph before and after, as two small bar charts of text.

    The specification's Figure 4. One line per paragraph in reading order: its identifier, a bar
    and the number. Both charts use one scale, and a paragraph outside its chart's signal band
    is marked.
    """
    values = [*before.paragraph_signal.values(), *after.paragraph_signal.values()]
    top = max(values, default=0.0)
    scale = width / top if top > 0 else 0.0
    labels = [*before.paragraph_signal, *after.paragraph_signal]
    label_width = max((len(label) for label in labels), default=2)
    lines = _chart_block(before_title, before, scale, label_width)
    lines.append("")
    lines += _chart_block(after_title, after, scale, label_width)
    return "\n".join(lines)


# ====================================================================== report.md


def _snippet(measurement: Measurement, paragraph_id: str) -> str:
    words = measurement.structure.text_of(paragraph_id).split()
    text = " ".join(words[:SNIPPET_WORDS])
    return text + ("..." if len(words) > SNIPPET_WORDS else "")


def _scores_table(edited: Measurement, final: Measurement | None) -> list[str]:
    def row(name: str, pick) -> str:
        last = pick(final) if final is not None else "not measured"
        return f"| {name} | {pick(edited)} | {last} |"

    return [
        "| | Edited work | Final text |",
        "|---|---|---|",
        row("Body paragraphs", lambda m: len(m.structure.body_paragraphs)),
        row("Body sentences", lambda m: len(m.structure.body_sentences)),
        row("Total signal", lambda m: _number(m.total_signal)),
        row("Mean disjointedness", lambda m: f"{m.mean_disjointedness:.2f}"),
        row("Signal smoothness", lambda m: f"{m.signal_smoothness:.2f}"),
        row("Noise sentences", lambda m: m.noise_count),
        row(
            "Key points with no signal sentence",
            lambda m: ", ".join(m.missing_key_points) or "none",
        ),
    ]


def _missing_key_points(result: RunResult, measurement: Measurement) -> list[str]:
    """The key points no signal sentence conveys, by name, so the reader need not look up ids."""
    missing = measurement.missing_key_points
    if not missing or result.outline is None:
        return []
    lines = ["", "Key points that no signal sentence conveys:", ""]
    for index, section in enumerate(result.outline.sections):
        where = "the opening" if index == 0 else f"under '{section.heading}'"
        for point in section.key_points:
            if point.id in missing:
                lines.append(f"- `{point.id}`, {where}: {point.statement}")
    return lines


def _band_lines(measurement: Measurement, parameters: Parameters, measured: str) -> list[str]:
    lines = [f"Measured on {measured}."]
    band = measurement.signal_band
    lines.append("")
    if band is None:
        lines.append(
            "**Signal.** There are fewer than three body paragraphs, so there is no signal band."
        )
    else:
        low, high = band
        lines.append(
            f"**Signal.** The band is {_number(low)} to {_number(high)} ({parameters.theta_lo:g} "
            f"and {parameters.theta_hi:g} times the median paragraph signal)."
        )
        lines.append("")
        outside = measurement.outside_signal_band
        for paragraph in outside:
            value = measurement.paragraph_signal[paragraph]
            side = "below" if value < low else "above"
            lines.append(
                f"- `{paragraph}`, signal {_number(value)}, {side} the band: "
                f'"{_snippet(measurement, paragraph)}"'
            )
        if not outside:
            lines.append("- No paragraph is outside it.")
    lines.append("")
    lines.append(
        f"**Disjointedness.** The preferred band is {parameters.delta_lo:g} to "
        f"{parameters.delta_hi:g}."
    )
    lines.append("")
    outside = measurement.outside_disjointedness_band
    for paragraph in outside:
        value = measurement.structure.paragraph(paragraph).disjointedness or 0.0
        side = "below" if value < parameters.delta_lo else "above"
        lines.append(
            f"- `{paragraph}`, disjointedness {value:.2f}, {side} the band: "
            f'"{_snippet(measurement, paragraph)}"'
        )
    if not outside:
        lines.append("- No paragraph is outside it.")
    return lines


def _passes(result: RunResult) -> list[str]:
    lines = [
        "| Pass | Mean disjointedness | Signal smoothness | Noise sentences | Moved | Removed "
        "| Split | Merged |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for record in result.report.passes:
        m = record.measurement
        if record.pair_table is None:
            did = "- | - | - | -"
        else:
            counts = operation_counts(record.operations)
            did = f"{counts['move']} | {counts['remove']} | {counts['split']} | {counts['merge']}"
        lines.append(
            f"| {record.number} | {m.mean_disjointedness:.2f} | {m.signal_smoothness:.2f} | "
            f"{m.noise_count} | {did} |"
        )
    lines.append("")
    lines.append("A dash means the pass measured the work and did not reshuffle it.")
    noted = [record for record in result.report.passes if record.notes]
    if noted:
        lines.append("")
    for record in noted:
        lines.append(f"- Pass {record.number}: " + "; ".join(record.notes) + ".")
    return lines


def _usage_table(usage: Sequence[ModelUsage]) -> list[str]:
    lines = [
        "| Model | Used for | Requests | Input tokens | Output tokens |",
        "|---|---|---|---|---|",
    ]
    for entry in usage:
        requests = f"{entry.requests:,}"
        if entry.cache_hits:
            requests += f" (and {entry.cache_hits:,} answers from the cache)"
        lines.append(
            f"| {entry.model} ({entry.provider}), {entry.label} | {', '.join(entry.jobs)} | "
            f"{requests} | {entry.input_tokens:,} | {entry.output_tokens:,} |"
        )
    return lines


def _own_counts(result: RunResult, usage: Sequence[ModelUsage]) -> str:
    theirs = tuple(f"{entry.key}_" for entry in usage)
    parts = [
        f"{name.replace('_', ' ')} {value}"
        for name, value in result.report.counts.items()
        if not name.startswith(theirs)
    ]
    return "The Controller's own counts: " + ", ".join(parts) + "."


_STAGE_NAMES = {"outline": "Outline", "draft": "Draft", "final": "Final text"}

_OUTCOME_WORDS = {
    "revised": "revised after the critique",
    "kept": "the revision was not used",
    "unchanged": "no change asked for",
    "notes": "notes for the reader of this report; the text was not changed",
    "failed": "not reviewed",
}


def _review_section(review: ReviewLog | None, requested: bool) -> list[str]:
    """The ``## Review`` section: which stages the second writer reviewed, by which model, and
    what it said. Empty when review was not asked for."""
    if review is None:
        if not requested:
            return []
        return ["", "## Review by the second writer", "", NO_REVIEWER_NOTE]
    reviewed = review.reviewed_stages()
    lines = ["", "## Review by the second writer", ""]
    if reviewed:
        names = ", ".join(_STAGE_NAMES[stage].lower() for stage in reviewed)
        lines.append(f"Reviewed by {review.reviewer} at: {names}.")
    else:
        lines.append(f"Review was on ({review.reviewer}), but no stage was reviewed in this run.")
    lines.append(
        "Review happens only at the outline, the first draft and the final text, never inside "
        "the edit loop, which may not change a sentence (GL-2, RS-5)."
    )
    for entry in review.entries:
        label = _STAGE_NAMES[entry.stage]
        if review.rounds > 1 and entry.stage != "final":
            label += f", round {entry.round}"
        words = _OUTCOME_WORDS[entry.outcome]
        if entry.detail:
            words += f": {entry.detail}"
        lines += ["", f"**{label}** ({words}).", ""]
        if entry.critique is not None:
            if entry.critique.summary:
                lines.append(entry.critique.summary)
                lines.append("")
            lines += [f"- {point}" for point in entry.critique.points]
            if not entry.critique.points:
                lines.append("- Nothing to change.")
    lines += [
        "",
        f"Each critique, and each original and revision, is kept in `{REVIEW_DIR}/` in the "
        "run's record folder.",
    ]
    return lines


def render_report(
    result: RunResult,
    usage: Sequence[ModelUsage] = (),
    *,
    parameters: Parameters | None = None,
    final_path: str | Path | None = None,
    review: ReviewLog | None = None,
    review_requested: bool = False,
) -> str:
    """Write the report of a run as Markdown for a person.

    ``usage`` is ``Components.usage()``. ``parameters`` are the run's (for the band limits).
    ``final_path`` is where the final text was saved, named in the report when given.
    ``review`` is ``Components.review_log``; ``review_requested`` says review was asked for, so
    a run that could not review says why.
    """
    parameters = parameters if parameters is not None else Parameters()
    report = result.report
    title = result.brief.title or (result.outline.title if result.outline else "") or "Untitled"
    lines = [f"# Report: {title}", "", f"**Outcome: {outcome_line(result.outcome)}**", ""]
    for note in report.notes:
        lines.append(f"- {note}")
    if report.notes:
        lines.append("")
    if result.text is None:
        lines.append("No text was delivered.")
    else:
        where = f" (`{Path(final_path).name}`)" if final_path else ""
        lines.append(f"The final text{where} is {len(result.text.split()):,} words long.")
    lines.append(f"The full record of the run is in `{result.record_dir}`.")

    edited = report.final
    if edited is not None:
        final = result.final_measurement
        lines += ["", "## Final scores", ""]
        lines += _scores_table(edited, final)
        lines += [
            "",
            "The edited work is what the edit loop ended with. The final text is that work "
            "after stitching and humanizing, measured once (FD-4).",
        ]
        lines += _missing_key_points(result, final if final is not None else edited)
        lines += ["", "## Paragraphs outside the preferred bands", ""]
        if final is not None:
            lines += _band_lines(final, parameters, "the final text")
        else:
            lines += _band_lines(edited, parameters, "the edited work")

    if report.passes:
        lines += ["", "## What each pass did", ""]
        lines += _passes(result)
        if edited is not None:
            lines += [
                "",
                "## Signal per paragraph, before and after",
                "",
                "```text",
                signal_chart(report.passes[0].measurement, edited),
                "```",
            ]

    lines += _review_section(review, review_requested or review is not None)

    lines += ["", "## Requests and tokens", ""]
    if usage:
        lines += _usage_table(usage)
        lines.append("")
    lines.append(_own_counts(result, usage))
    return "\n".join(lines) + "\n"
