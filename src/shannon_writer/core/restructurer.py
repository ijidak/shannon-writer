"""The Restructurer: stage 2 of the edit loop (specification, Section 5.4 and Algorithm 3).

Given a measured structure, its measurement and the pair table, a reshuffle runs four steps in
the order RS-6 requires:

1. **Reorder** (RS-1). Each section's body paragraphs are put in the order with the lowest cost
   (Equation 3): the disjointedness of the link from the section's anchor to its first
   paragraph, between neighbours, and from its last paragraph to the next anchor when there is
   one. Every link value comes from the pair table. A new order is adopted only if its cost is
   lower than the current one's by more than ``eps_r``, the reorder margin (ADR 0019; with
   ``eps_r = 0`` that is the specification's "costs less"). A section of at most ``r_exact``
   paragraphs gets the true best order (Held-Karp); a larger one gets a local search that starts
   from the current order and so never costs more. An order the margin holds back is not an
   operation; the notes say what it would have cost.
2. **Prune** (RS-2). Every body sentence with a utility of zero or less is removed, except a
   sentence scored as repeating another whose original no longer comes before it. A paragraph
   left with no sentences goes with its last sentence.
3. **Split** (RS-3). The thresholds are ``theta_lo`` and ``theta_hi`` times the median signal of
   the body paragraphs after pruning; with fewer than three body paragraphs the reshuffle stops
   after step 2. A paragraph above the high threshold, with at least two sentences, is divided
   at the boundary that balances the two parts best (the earliest on a tie), if both parts
   reach the low threshold.
4. **Merge** (RS-4). In reading order, a paragraph below the low threshold is joined to a
   neighbour in its section that was not merged in this pass, if the joined signal does not
   exceed the high threshold. With two such neighbours, the one with the lower disjointedness
   on the link to it is chosen, the previous one on a tie. A part made by step 3 uses its
   parent's link values.

It is arithmetic on the scores: no model is called and no sentence text changes (RS-5). The
same inputs always give the same outputs (GL-2). Every change is an ``Operation`` carrying the
scores that justified it, and replaying the operations in order on the input gives the output.

Numbers are compared with a tolerance of ``TOLERANCE``, so that two costs or signals that are
equal on paper but differ in the last bit of a float count as a tie (ADR 0008).

A structure may have a paragraph fixed in last place (``Paragraph.fixed``, ADR 0023). Step 1
then orders the other paragraphs of its section before it, counting the link from the last of
them to it as it counts the link to a next anchor. Step 2 treats it like any other paragraph.
Steps 3 and 4 count its signal in the median, never divide it, and never join it to a
neighbour. The mark is read from the structure, so the four arguments of ``reshuffle`` are
still all a replay needs. With no paragraph fixed, nothing here differs.

Use ``reshuffle`` for the interface's ``(structure, operations)`` pair, ``reshuffle_in_detail``
for the notes and thresholds as well, or ``DefaultRestructurer`` where an object that satisfies
the ``Restructurer`` protocol is wanted.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from shannon_writer.core.measurement import (
    Measurement,
    PairTable,
    paragraph_signals,
    signal,
    signal_thresholds,
)
from shannon_writer.core.parameters import Parameters
from shannon_writer.core.record import Operation
from shannon_writer.core.structure import Reason, Structure, StructureError

TOLERANCE = 1e-9
"""Two costs or signals closer than this are equal. Scores are given to a few decimals."""


@dataclass(frozen=True)
class ReshuffleResult:
    """Everything a reshuffle produced.

    ``structure`` and ``operations`` are what ``Restructurer.reshuffle`` returns. ``notes``
    says, one line each, what the pass declined or deferred: a reorder the margin ``eps_r`` held
    back (with the cost it would have reached), a removal kept back under RS-2, a
    paragraph too short to divide, a split or merge the thresholds ruled out, the split and
    merge steps skipped. They are meant for ``PassRecord.notes``. ``signal_band`` is
    ``(tau_lo, tau_hi)`` as computed after pruning, or ``None`` when steps 3 and 4 were skipped.
    """

    structure: Structure
    operations: tuple[Operation, ...]
    notes: tuple[str, ...]
    signal_band: tuple[float, float] | None


def reshuffle(
    structure: Structure,
    measurement: Measurement,
    pair_table: PairTable,
    parameters: Parameters,
) -> tuple[Structure, tuple[Operation, ...]]:
    """Reorder, prune, split and merge; return the next structure and the operations applied.

    See ``reshuffle_in_detail`` for what the arguments must be and what is raised.
    """
    result = reshuffle_in_detail(structure, measurement, pair_table, parameters)
    return result.structure, result.operations


def reshuffle_in_detail(
    structure: Structure,
    measurement: Measurement,
    pair_table: PairTable,
    parameters: Parameters,
) -> ReshuffleResult:
    """Run the four steps of Algorithm 3 and return the result with its notes.

    ``structure`` is the measured structure, ``measurement.structure``: every sentence has a
    utility score. ``pair_table`` holds every pair ``PairTable.required_pairs(structure)``
    names. Raises ``ValueError`` if a sentence is unscored, a score is inconsistent, the
    structure is not the measured one, a pair is missing or the parameters are out of range,
    and ``StructureError`` if the structure breaks an invariant.
    """
    _check_inputs(structure, measurement, pair_table, parameters)
    run = _Pass(structure, pair_table, parameters)
    run.reorder()
    run.prune()
    band = run.thresholds()
    if band is not None:
        run.split(band)
        run.merge(band)
    return ReshuffleResult(run.work, tuple(run.operations), tuple(run.notes), band)


class DefaultRestructurer:
    """The Restructurer of the specification, as an object for the Controller to be given.

    It holds nothing: ``reshuffle`` is the module function of the same name.
    """

    def reshuffle(
        self,
        structure: Structure,
        measurement: Measurement,
        pair_table: PairTable,
        parameters: Parameters,
    ) -> tuple[Structure, tuple[Operation, ...]]:
        """Reorder, prune, split and merge; return the next structure and what was done."""
        return reshuffle(structure, measurement, pair_table, parameters)

    def reshuffle_in_detail(
        self,
        structure: Structure,
        measurement: Measurement,
        pair_table: PairTable,
        parameters: Parameters,
    ) -> ReshuffleResult:
        """As ``reshuffle``, with the notes and the signal band as well."""
        return reshuffle_in_detail(structure, measurement, pair_table, parameters)


# ---------------------------------------------------------------------- ordering a section


def best_order(
    start: Sequence[float],
    links: Sequence[Sequence[float]],
    end: Sequence[float],
) -> tuple[int, ...]:
    """The cheapest order of ``r`` paragraphs, by the Held-Karp dynamic program.

    ``start[j]`` is the link from the anchor to paragraph ``j``, ``links[i][j]`` the link from
    paragraph ``i`` to paragraph ``j``, and ``end[j]`` the link from paragraph ``j`` to the next
    anchor (all zeros when there is none). Paragraphs are numbered in their current order.
    Among orders whose costs tie, the one that is smallest position by position is returned,
    which keeps the earlier paragraph of the current order in the earlier position. Takes time
    in proportion to ``r * r * 2**r``.
    """
    count = len(start)
    if count == 0:
        return ()
    full = (1 << count) - 1
    # rest[mask][last]: the cheapest way to finish, having placed the paragraphs in ``mask``
    # and ending, so far, with ``last``.
    rest: list[list[float]] = [[math.inf] * count for _ in range(full + 1)]
    for last in range(count):
        rest[full][last] = end[last]
    for mask in range(full - 1, 0, -1):
        for last in range(count):
            if not mask >> last & 1:
                continue
            best = math.inf
            row = links[last]
            for following in range(count):
                if mask >> following & 1:
                    continue
                value = row[following] + rest[mask | 1 << following][following]
                if value < best:
                    best = value
            rest[mask][last] = best
    lowest = min(start[j] + rest[1 << j][j] for j in range(count))
    # Walk forward, taking the lowest-numbered paragraph that still allows the lowest cost.
    order = [next(j for j in range(count) if start[j] + rest[1 << j][j] <= lowest + TOLERANCE)]
    mask = 1 << order[0]
    while mask != full:
        last = order[-1]
        target = rest[mask][last]
        following = next(
            j
            for j in range(count)
            if not mask >> j & 1 and links[last][j] + rest[mask | 1 << j][j] <= target + TOLERANCE
        )
        order.append(following)
        mask |= 1 << following
    return tuple(order)


def improved_order(
    start: Sequence[float],
    links: Sequence[Sequence[float]],
    end: Sequence[float],
) -> tuple[int, ...]:
    """A low-cost order for a section too large to solve exactly; never worse than the current.

    Starts from the current order ``0, 1, ..., r - 1`` and from the order a greedy walk from the
    anchor gives. Each is improved by moving one paragraph to another place while that lowers
    the cost, and the cheaper result is returned, the one from the current order on a tie.
    """
    count = len(start)
    if count == 0:
        return ()
    current = local_search(tuple(range(count)), start, links, end)
    greedy = local_search(_greedy(start, links), start, links, end)
    if order_cost(greedy, start, links, end) < order_cost(current, start, links, end) - TOLERANCE:
        return greedy
    return current


def local_search(
    order: tuple[int, ...],
    start: Sequence[float],
    links: Sequence[Sequence[float]],
    end: Sequence[float],
) -> tuple[int, ...]:
    """Improve ``order`` by moving one paragraph at a time until no single move lowers the cost.

    Moves are tried in a fixed order (paragraph position, then target position) and the first
    that lowers the cost is taken, so the result is deterministic and never costs more.
    """
    work = list(order)
    count = len(work)

    def link(a: int | None, b: int | None) -> float:
        if a is None:
            return 0.0 if b is None else start[b]
        if b is None:
            return end[a]
        return links[a][b]

    improved = True
    while improved:
        improved = False
        for i in range(count):
            moving = work[i]
            before = work[i - 1] if i > 0 else None
            after = work[i + 1] if i + 1 < count else None
            saved = link(before, moving) + link(moving, after) - link(before, after)
            rest = work[:i] + work[i + 1 :]
            for gap in range(count):
                if gap == i:
                    continue
                left = rest[gap - 1] if gap > 0 else None
                right = rest[gap] if gap < len(rest) else None
                added = link(left, moving) + link(moving, right) - link(left, right)
                if added - saved < -TOLERANCE:
                    rest.insert(gap, moving)
                    work = rest
                    improved = True
                    break
            if improved:
                break
    return tuple(work)


def order_cost(
    order: Sequence[int],
    start: Sequence[float],
    links: Sequence[Sequence[float]],
    end: Sequence[float],
) -> float:
    """The cost (Equation 3) of reading the paragraphs in ``order`` between the two anchors."""
    if not order:
        return 0.0
    values = [start[order[0]], end[order[-1]]]
    values += [links[a][b] for a, b in zip(order, order[1:], strict=False)]
    return math.fsum(values)


def _greedy(start: Sequence[float], links: Sequence[Sequence[float]]) -> tuple[int, ...]:
    """Walk from the anchor, each time to the unplaced paragraph with the lowest link."""
    count = len(start)
    left = list(range(count))
    first = min(left, key=lambda j: (start[j], j))
    order = [first]
    left.remove(first)
    while left:
        following = min(left, key=lambda j: (links[order[-1]][j], j))
        order.append(following)
        left.remove(following)
    return tuple(order)


# ---------------------------------------------------------------------- the pass


class _Pass:
    """One reshuffle in progress: the structure so far, the operations and the notes."""

    def __init__(self, structure: Structure, table: PairTable, parameters: Parameters) -> None:
        self.original = structure
        self.work = structure
        self.table = table
        self.parameters = parameters
        self.operations: list[Operation] = []
        self.notes: list[str] = []
        self.parent: dict[str, str] = {}
        """For each part made by step 3, the paragraph it came from."""

    def apply(self, operation: Operation) -> None:
        """Apply an operation and record it, unless it leaves the structure as it was."""
        changed = operation.apply(self.work)
        if changed is not self.work:
            self.work = changed
            self.operations.append(operation)

    def check(self, step: str) -> None:
        """Stop with ``StructureError`` if a step broke an invariant. It never should."""
        problems = self.work.check_invariants(original=self.original)
        if problems:
            raise StructureError(f"the {step} step broke an invariant: " + "; ".join(problems))

    def link(self, first: str, second: str) -> float:
        """``D(first -> second)`` from the pair table, a split part taking its parent's links."""
        return self.table.link(self.parent.get(first, first), self.parent.get(second, second))

    # ---------------------------------------------------------- step 1

    def reorder(self) -> None:
        anchors = self.work.anchors
        for section, anchor in enumerate(anchors):
            paragraphs = self.work.section_body(section)
            body = [p.id for p in paragraphs if not p.fixed]
            if len(body) < 2:
                continue
            following = anchors[section + 1].id if section + 1 < len(anchors) else None
            if paragraphs[-1].fixed:
                # The fixed paragraph ends the work, so no anchor follows; the others are
                # ordered before it and the link into it counts (ADR 0023).
                following = paragraphs[-1].id
            start = [self.table.link(anchor.id, b) for b in body]
            links = [[0.0 if a == b else self.table.link(a, b) for b in body] for a in body]
            end = [0.0 if following is None else self.table.link(b, following) for b in body]
            before = order_cost(range(len(body)), start, links, end)
            if len(body) <= self.parameters.r_exact:
                order = best_order(start, links, end)
            else:
                order = improved_order(start, links, end)
            after = order_cost(order, start, links, end)
            if not after < before - TOLERANCE:
                continue
            margin = self.parameters.eps_r
            if not before - after > margin + TOLERANCE:
                self.notes.append(
                    f"Section {section}: kept its order; reordering to "
                    f"{', '.join(body[i] for i in order)} would lower its cost only from "
                    f"{before:g} to {after:g}, by {before - after:.6g}, not more than the reorder "
                    f"margin eps_r = {margin:g}."
                )
                continue
            scores = {"section": float(section), "cost_before": before, "cost_after": after}
            for position, index in enumerate(order):
                self.apply(Operation.move(body[index], position, scores))
            self.notes.append(
                f"Section {section}: reordered to {', '.join(body[i] for i in order)}; "
                f"cost {before:g} -> {after:g}."
            )
        self.check("reorder")

    # ---------------------------------------------------------- step 2

    def prune(self) -> None:
        position = {s.id: i for i, s in enumerate(self.work.sentences)}
        doomed: list[tuple[str, str, float]] = []
        for paragraph in self.work.body_paragraphs:
            for sentence in self.work.sentences_of(paragraph):
                if not sentence.is_noise:
                    continue
                original = sentence.repeats
                if sentence.reason is Reason.REPEATS and not (
                    original in position and position[original] < position[sentence.id]
                ):
                    self.notes.append(
                        f"Kept {sentence.id} for this pass (RS-2): it repeats {original}, "
                        "which no longer comes before it."
                    )
                    continue
                doomed.append((paragraph.id, sentence.id, sentence.utility or 0.0))
        for paragraph_id, sentence_id, utility in doomed:
            self.apply(Operation.remove(sentence_id, {"utility": utility}))
            if not any(p.id == paragraph_id for p in self.work.paragraphs):
                self.notes.append(f"Removed paragraph {paragraph_id}: no sentences were left.")
        self.check("prune")

    # ---------------------------------------------------------- thresholds

    def thresholds(self) -> tuple[float, float] | None:
        signals = list(paragraph_signals(self.work).values())
        band = signal_thresholds(signals, self.parameters.theta_lo, self.parameters.theta_hi)
        if band is None:
            self.notes.append(
                f"Split and merge skipped: {len(signals)} body paragraph(s), fewer than three."
            )
            return None
        if band[1] <= 0:
            self.notes.append("Split and merge skipped: the median paragraph signal is zero.")
            return None
        return band

    # ---------------------------------------------------------- step 3

    def split(self, band: tuple[float, float]) -> None:
        low, high = band
        for paragraph in self.work.body_paragraphs:
            sentences = self.work.sentences_of(paragraph.id)
            utilities = [s.utility or 0.0 for s in sentences]
            total = signal(utilities)
            if not total > high + TOLERANCE:
                continue
            if paragraph.fixed:
                self.notes.append(
                    f"Paragraph {paragraph.id} is above the split threshold ({total:g} > "
                    f"{high:g}) but is fixed in last place and is never divided (ADR 0023)."
                )
                continue
            if len(sentences) < 2:
                self.notes.append(
                    f"Paragraph {paragraph.id} is above the split threshold ({total:g} > "
                    f"{high:g}) but has one sentence and cannot be divided."
                )
                continue
            cut, left, right = _balanced_cut(utilities)
            if left < low - TOLERANCE or right < low - TOLERANCE:
                self.notes.append(
                    f"Paragraph {paragraph.id} not divided: its most balanced parts "
                    f"({left:g} and {right:g}) do not both reach {low:g}."
                )
                continue
            scores = {
                "signal": total,
                "first_signal": left,
                "second_signal": right,
                "tau_lo": low,
                "tau_hi": high,
            }
            split = Operation.split(paragraph.id, sentences[cut - 1].id, scores)
            self.apply(split)
            for part in split.created:
                self.parent[part] = self.parent.get(paragraph.id, paragraph.id)
        self.check("split")

    # ---------------------------------------------------------- step 4

    def merge(self, band: tuple[float, float]) -> None:
        low, high = band
        signals = paragraph_signals(self.work)
        merged: set[str] = set()
        for paragraph_id in list(signals):
            if paragraph_id in merged or not signals[paragraph_id] < low - TOLERANCE:
                continue
            own = signals[paragraph_id]
            paragraphs = self.work.paragraphs
            index = next(i for i, p in enumerate(paragraphs) if p.id == paragraph_id)
            if paragraphs[index].fixed:
                self.notes.append(
                    f"Paragraph {paragraph_id} stays below the merge threshold ({own:g} < "
                    f"{low:g}): it is fixed in last place and is never merged (ADR 0023)."
                )
                continue
            section = paragraphs[index].section
            candidates: list[tuple[str, str, str]] = []  # (neighbour, first, second)
            for neighbour_index in (index - 1, index + 1):
                if not 0 <= neighbour_index < len(paragraphs):
                    continue
                neighbour = paragraphs[neighbour_index]
                if not neighbour.is_body or neighbour.section != section or neighbour.fixed:
                    continue
                if neighbour.id in merged:
                    continue
                if own + signals[neighbour.id] > high + TOLERANCE:
                    continue
                if neighbour_index < index:
                    candidates.append((neighbour.id, neighbour.id, paragraph_id))
                else:
                    candidates.append((neighbour.id, paragraph_id, neighbour.id))
            if not candidates:
                self.notes.append(
                    f"Paragraph {paragraph_id} stays below the merge threshold ({own:g} < "
                    f"{low:g}): no neighbour in its section can take it."
                )
                continue
            chosen = candidates[0]
            if len(candidates) == 2:
                previous, following = candidates
                if self.link(following[1], following[2]) < (
                    self.link(previous[1], previous[2]) - TOLERANCE
                ):
                    chosen = following
            neighbour_id, first, second = chosen
            scores = {
                "signal": own,
                "neighbour_signal": signals[neighbour_id],
                "merged_signal": own + signals[neighbour_id],
                "link": self.link(first, second),
                "tau_lo": low,
                "tau_hi": high,
            }
            merge = Operation.merge(first, second, scores)
            self.apply(merge)
            merged.update((first, second, *merge.created))
        self.check("merge")


def _balanced_cut(utilities: Sequence[float]) -> tuple[int, float, float]:
    """The boundary that makes the two parts' signals most nearly equal, the earliest on a tie.

    Returns the number of sentences in the first part and the two signals.
    """
    best: tuple[int, float, float] | None = None
    best_gap = math.inf
    for cut in range(1, len(utilities)):
        left, right = signal(utilities[:cut]), signal(utilities[cut:])
        gap = abs(left - right)
        if gap < best_gap - TOLERANCE:
            best, best_gap = (cut, left, right), gap
    assert best is not None
    return best


# ---------------------------------------------------------------------- input checks


def _check_inputs(
    structure: Structure,
    measurement: Measurement,
    pair_table: PairTable,
    parameters: Parameters,
) -> None:
    problems = parameters.problems()
    if problems:
        raise ValueError("the parameters are out of range: " + "; ".join(problems))
    broken = structure.check_invariants()
    if broken:
        raise StructureError("the structure breaks an invariant: " + "; ".join(broken))
    if not structure.same_as(measurement.structure):
        raise ValueError("the structure is not the one the measurement measured")
    for sentence in structure.sentences:
        if sentence.score is None:
            raise ValueError(f"sentence {sentence.id} has not been measured")
        faults = sentence.score.problems()
        if faults:
            raise ValueError(f"sentence {sentence.id} has an invalid score: " + "; ".join(faults))
    missing = pair_table.missing_pairs(structure)
    if missing:
        shown = ", ".join(f"{a}->{b}" for a, b in missing[:5])
        more = f" and {len(missing) - 5} more" if len(missing) > 5 else ""
        raise ValueError(f"the pair table is missing {shown}{more}")
