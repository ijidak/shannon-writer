"""Measurements: the derived quantities of the specification's Section 4.5, and the pair table.

Each quantity is a plain function, so the Measurer, the Restructurer, the Controller and the
conformance check all compute it the same way. The functions that take a ``Structure`` need it
to be measured: every sentence scored, every paragraph given a disjointedness. They raise
``ValueError`` if it is not.

``Measurement`` gathers the scores and every quantity for one structure. ``PairTable`` holds
the extra disjointedness scores the reorder step needs.
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Self

from shannon_writer.core.jsonio import JsonRecord, as_tuples
from shannon_writer.core.outline import Outline
from shannon_writer.core.parameters import Parameters
from shannon_writer.core.structure import Sentence, Structure

MIN_BODY_PARAGRAPHS_FOR_BAND = 3
"""With fewer body paragraphs the median signal means little and no signal band is set."""


# ---------------------------------------------------------------------- on plain numbers


def signal(utilities: Sequence[float]) -> float:
    """The signal of a paragraph: the sum of its sentences' utilities that are above zero.

    Noise sentences add nothing. Utilities 2, -1, 1 give a signal of 3.
    """
    return math.fsum(u for u in utilities if u > 0)


def signal_smoothness(signals: Sequence[float]) -> float:
    """Signal smoothness: the standard deviation of paragraph signal divided by its mean.

    The standard deviation is the population one. Paragraphs that all carry the same signal
    give 0. So do no paragraphs at all, and paragraphs that carry no signal at all, where the
    ratio has no value. Signals 3, 11, 1, 1, 4, 5, 4 give 0.76.
    """
    if not signals:
        return 0.0
    mean = statistics.fmean(signals)
    if mean == 0:
        return 0.0
    return statistics.pstdev(signals) / mean


def windowed_signal(utilities: Sequence[float], window: int) -> tuple[float, ...]:
    """The windowed signal for one window length: the mean utility of each run of sentences.

    The first value is for the first ``window`` sentences and each later value moves the
    window on by one sentence, so there is one value per position ``t >= window``. Fewer
    sentences than ``window`` give no values. Utilities 2, -1, 1 with a window of 3 give one
    value, 0.67.
    """
    if window < 1:
        raise ValueError("a window is at least one sentence long")
    return tuple(
        math.fsum(utilities[t - window : t]) / window for t in range(window, len(utilities) + 1)
    )


def cumulative_utility(utilities: Sequence[float]) -> tuple[float, ...]:
    """Cumulative utility: the running total of utility after each sentence.

    A reader has a reason to go on while this keeps rising.
    """
    totals: list[float] = []
    total = 0.0
    for utility in utilities:
        total += utility
        totals.append(total)
    return tuple(totals)


def signal_thresholds(
    signals: Sequence[float], theta_lo: float, theta_hi: float
) -> tuple[float, float] | None:
    """The signal band ``(tau_lo, tau_hi)``: the two thetas times the median paragraph signal.

    Returns ``None`` with fewer than three paragraphs, where the specification says the median
    means little and the split and merge steps are skipped. Signals 3, 1, 1, 11, 4, 5, 4 with
    thetas 0.5 and 2 give (2, 8).
    """
    if len(signals) < MIN_BODY_PARAGRAPHS_FOR_BAND:
        return None
    median = statistics.median(signals)
    return theta_lo * median, theta_hi * median


def outside_signal_band(
    signals: Mapping[str, float], band: tuple[float, float] | None
) -> tuple[str, ...]:
    """The paragraphs whose signal is below ``tau_lo`` or above ``tau_hi``, in the given order.

    ``signals`` maps paragraph identifiers to signals. With no band, no paragraph is outside.
    """
    if band is None:
        return ()
    low, high = band
    return tuple(pid for pid, value in signals.items() if value < low or value > high)


# ---------------------------------------------------------------------- on a structure


def _utility(sentence: Sentence) -> float:
    if sentence.score is None:
        raise ValueError(f"sentence {sentence.id} has not been measured")
    return sentence.score.utility


def body_utilities(structure: Structure) -> tuple[float, ...]:
    """The utility of every body sentence, in reading order."""
    return tuple(_utility(sentence) for sentence in structure.body_sentences)


def paragraph_signals(structure: Structure) -> dict[str, float]:
    """The signal of each body paragraph, by paragraph identifier, in reading order."""
    return {
        paragraph.id: signal([_utility(s) for s in structure.sentences_of(paragraph)])
        for paragraph in structure.body_paragraphs
    }


def total_disjointedness(structure: Structure) -> float:
    """Total disjointedness: the sum over every paragraph, the title's 1 included."""
    values = []
    for paragraph in structure.paragraphs:
        if paragraph.disjointedness is None:
            raise ValueError(f"paragraph {paragraph.id} has not been measured")
        values.append(paragraph.disjointedness)
    return math.fsum(values)


def mean_disjointedness(structure: Structure) -> float:
    """Mean disjointedness: the total divided by the number of paragraphs."""
    return total_disjointedness(structure) / len(structure.paragraphs)


def noise_count(structure: Structure) -> int:
    """The noise count: the body sentences with a utility of zero or less."""
    return sum(1 for utility in body_utilities(structure) if utility <= 0)


def missing_key_points(structure: Structure, outline: Outline) -> tuple[str, ...]:
    """The identifiers of the outline's key points that no signal sentence conveys.

    They come back in outline order. A key point named only by a noise sentence is missing.
    """
    conveyed: set[str] = set()
    for sentence in structure.sentences:
        if _utility(sentence) > 0:
            conveyed.update(sentence.key_points)
    return tuple(point.id for point in outline.key_points if point.id not in conveyed)


def outside_disjointedness_band(structure: Structure, low: float, high: float) -> tuple[str, ...]:
    """The body paragraphs whose disjointedness is below ``low`` or above ``high``."""
    outside = []
    for paragraph in structure.body_paragraphs:
        if paragraph.disjointedness is None:
            raise ValueError(f"paragraph {paragraph.id} has not been measured")
        if paragraph.disjointedness < low or paragraph.disjointedness > high:
            outside.append(paragraph.id)
    return tuple(outside)


# ---------------------------------------------------------------------- the measurement


@dataclass(frozen=True)
class Measurement(JsonRecord):
    """One measurement of a structure: its scores and the quantities derived from them.

    Build one with ``Measurement.of``. The fields are stored, not recomputed on reading, so a
    saved measurement loads back exactly as it was written. The dictionaries are part of a
    record: read them, do not change them.
    """

    structure: Structure
    """The structure that was measured, with every score attached."""
    paragraph_signal: dict[str, float]
    """The signal of each body paragraph, by identifier, in reading order."""
    total_signal: float
    """The sum of the paragraph signals."""
    total_disjointedness: float
    """J: the sum of every paragraph's disjointedness."""
    mean_disjointedness: float
    """J divided by the number of paragraphs."""
    noise_count: int
    """The number of noise sentences in body paragraphs."""
    signal_smoothness: float
    """The standard deviation of paragraph signal divided by its mean."""
    windowed_signal: dict[int, tuple[float, ...]]
    """For each window length, the windowed signal at each position of the body sentences."""
    cumulative_utility: tuple[float, ...]
    """The running total of utility after each body sentence."""
    missing_key_points: tuple[str, ...]
    """The outline's key points that no signal sentence conveys."""
    signal_band: tuple[float, float] | None
    """``(tau_lo, tau_hi)``, or ``None`` with fewer than three body paragraphs."""
    outside_signal_band: tuple[str, ...]
    """The body paragraphs whose signal is outside ``signal_band``."""
    outside_disjointedness_band: tuple[str, ...]
    """The body paragraphs whose disjointedness is outside ``[delta_lo, delta_hi]``."""

    def __post_init__(self) -> None:
        as_tuples(
            self,
            "cumulative_utility",
            "missing_key_points",
            "outside_signal_band",
            "outside_disjointedness_band",
        )

    @classmethod
    def of(cls, structure: Structure, outline: Outline, parameters: Parameters) -> Self:
        """Compute the measurement of a structure that has all its scores attached."""
        utilities = body_utilities(structure)
        signals = paragraph_signals(structure)
        band = signal_thresholds(
            list(signals.values()), parameters.theta_lo, parameters.theta_hi
        )
        return cls(
            structure=structure,
            paragraph_signal=signals,
            total_signal=math.fsum(signals.values()),
            total_disjointedness=total_disjointedness(structure),
            mean_disjointedness=mean_disjointedness(structure),
            noise_count=noise_count(structure),
            signal_smoothness=signal_smoothness(list(signals.values())),
            windowed_signal={w: windowed_signal(utilities, w) for w in parameters.windows},
            cumulative_utility=cumulative_utility(utilities),
            missing_key_points=missing_key_points(structure, outline),
            signal_band=band,
            outside_signal_band=outside_signal_band(signals, band),
            outside_disjointedness_band=outside_disjointedness_band(
                structure, parameters.delta_lo, parameters.delta_hi
            ),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "structure": self.structure.to_dict(),
            "paragraph_signal": dict(self.paragraph_signal),
            "total_signal": self.total_signal,
            "total_disjointedness": self.total_disjointedness,
            "mean_disjointedness": self.mean_disjointedness,
            "noise_count": self.noise_count,
            "signal_smoothness": self.signal_smoothness,
            "windowed_signal": {str(w): list(v) for w, v in self.windowed_signal.items()},
            "cumulative_utility": list(self.cumulative_utility),
            "missing_key_points": list(self.missing_key_points),
            "signal_band": None if self.signal_band is None else list(self.signal_band),
            "outside_signal_band": list(self.outside_signal_band),
            "outside_disjointedness_band": list(self.outside_disjointedness_band),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        band = data["signal_band"]
        return cls(
            structure=Structure.from_dict(data["structure"]),
            paragraph_signal=dict(data["paragraph_signal"]),
            total_signal=data["total_signal"],
            total_disjointedness=data["total_disjointedness"],
            mean_disjointedness=data["mean_disjointedness"],
            noise_count=data["noise_count"],
            signal_smoothness=data["signal_smoothness"],
            windowed_signal={int(w): tuple(v) for w, v in data["windowed_signal"].items()},
            cumulative_utility=tuple(data["cumulative_utility"]),
            missing_key_points=tuple(data["missing_key_points"]),
            signal_band=None if band is None else (band[0], band[1]),
            outside_signal_band=tuple(data["outside_signal_band"]),
            outside_disjointedness_band=tuple(data["outside_disjointedness_band"]),
        )


# ---------------------------------------------------------------------- the pair table


@dataclass(frozen=True)
class PairTable(JsonRecord):
    """The disjointedness of the links the reorder step may create (Section 5.4, step 1).

    ``scores[(a, b)]`` is ``D(a -> b)``: the disjointedness of paragraph ``b`` when it directly
    follows paragraph ``a``. Both are paragraph identifiers of the structure the table was
    built for. For each section the table holds every ordered pair of its body paragraphs, the
    link from the section's anchor to each of them, and the link from each of them to the next
    anchor when there is one. ``required_pairs`` lists exactly those pairs.
    """

    scores: dict[tuple[str, str], float]

    def link(self, first: str, second: str) -> float:
        """Return ``D(first -> second)``. Raises ``KeyError`` if the pair was not scored."""
        return self.scores[(first, second)]

    def cost(self, path: Sequence[str]) -> float:
        """The cost of reading the paragraphs of ``path`` one after another (Equation 3).

        Give the section's anchor, its body paragraphs in the order to price, and the next
        anchor when there is one. The cost is the sum of the link between each neighbouring
        pair.
        """
        return math.fsum(self.link(a, b) for a, b in zip(path, path[1:], strict=False))

    @staticmethod
    def required_pairs(structure: Structure) -> tuple[tuple[str, str], ...]:
        """Every pair a table for ``structure`` must hold, in a fixed order.

        A section of ``r`` body paragraphs with an anchor after it needs ``r * (r + 1)`` pairs.
        """
        anchors = structure.anchors
        pairs: list[tuple[str, str]] = []
        for section, anchor in enumerate(anchors):
            body = [paragraph.id for paragraph in structure.section_body(section)]
            pairs += [(anchor.id, b) for b in body]
            pairs += [(a, b) for a in body for b in body if a != b]
            if section + 1 < len(anchors):
                pairs += [(a, anchors[section + 1].id) for a in body]
        return tuple(pairs)

    def missing_pairs(self, structure: Structure) -> tuple[tuple[str, str], ...]:
        """The pairs ``structure`` needs that this table does not hold."""
        return tuple(pair for pair in self.required_pairs(structure) if pair not in self.scores)

    def to_dict(self) -> dict[str, Any]:
        return {
            "pairs": [
                {"first": first, "second": second, "disjointedness": value}
                for (first, second), value in self.scores.items()
            ]
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        return cls(
            scores={
                (pair["first"], pair["second"]): pair["disjointedness"] for pair in data["pairs"]
            }
        )
