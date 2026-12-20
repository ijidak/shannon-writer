"""How many requests a persuasive run can make, worked out before it starts (specification,
Section 9.3, Equations 1 to 4, Proposition 3). It makes no request and reads no file: the
caller gives it a loaded project's truth count, the run's limits and the settings.

The figures come in two kinds, and the text says which is which:

- **The most** a run can make, for an unattended run, not counting retries. For the Reader this
  is Proposition 3 (Equation 2): ``2 N_s N_r + (n_0 + g X_max + 1) + (N_v + 1)``, and one more
  for the final verdict.
- **The expected** number, from Equation 3 with one attempt at an agreement and ``r = 3``
  negotiation requests: ``R = r + (n + 1) + 2`` and ``W = r + 2n + 3``, where the number of body
  segments ``n`` is its expected value, Equation 4: ``(n_0 + alpha) / (1 - alpha)``. These are
  model estimates, not measurements.

``n_0`` is the starting outline's size, Equation 1 (``PersuasiveParameters.starting_outline_size``).
The agreed outline may hold more truths, because negotiation adds and removes them, up to every
truth the project has; ``reader_most`` takes ``n_0`` as a parameter for that reason, and the text
also gives the figure for the largest agreed outline there can be.

**The Writer's most is not in the specification.** It gives the Writer's requests only as an
estimate (Equation 3). ``writer_most`` counts the Writer's requests the way Equation 3 does, at
the worst case of every limit, from how the flow in this program asks for them (see its
docstring). It is generous: it allows a ruling and a strengthening rewrite at every consultation.

**The edit loop and the final draft** add scoring requests and stitching and humanizing requests.
Their number depends on the length of the finished article, which is not known until it is
written, so no figure is given for them.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from shannon_writer.persuasive.parameters import PersuasiveParameters

if TYPE_CHECKING:
    from shannon_writer.config.settings import Settings

__all__ = [
    "NEGOTIATION_REQUESTS",
    "Estimate",
    "estimate",
    "estimate_lines",
    "expected_segments",
    "reader_most",
    "reader_expected",
    "writer_expected",
    "writer_most",
]

NEGOTIATION_REQUESTS = 3
"""``r`` in Equation 3 as the specification uses it in Section 9.3: the Reader's requests in the
negotiation of a run with one attempt (the worked example's)."""


def expected_segments(outline: int, accept_rate: float) -> float:
    """Equation 4: the expected number of body segments, ``(n_0 + alpha) / (1 - alpha)``, when
    each consultation is accepted with chance ``accept_rate`` and ``g = 1``."""
    return (outline + accept_rate) / (1 - accept_rate)


def reader_expected(segments: float, negotiation: int = NEGOTIATION_REQUESTS) -> float:
    """Equation 3: ``R = r + (n + 1) + 2``. The negotiation requests, one consultation per
    segment and one more, and two verdicts (on the draft and on the final text)."""
    return negotiation + (segments + 1) + 2


def writer_expected(segments: float, negotiation: int = NEGOTIATION_REQUESTS) -> float:
    """Equation 3: ``W = r + 2n + 3``. About one request per negotiation request, a ruling and a
    segment for each body segment, and three more (the selection, the title, the conclusion)."""
    return negotiation + 2 * segments + 3


def reader_most(parameters: PersuasiveParameters, outline: int) -> int:
    """Proposition 3 (Equation 2): the most requests the Reader gets in an unattended run's
    drafting flow, not counting retries: ``2 N_s N_r + (n_0 + g X_max + 1) + (N_v + 1)``.
    Add one for the final verdict."""
    p = parameters
    return (
        2 * p.max_starts * p.max_rounds
        + (outline + p.answers_per_question * p.pause_every + 1)
        + (p.max_revisions + 1)
    )


def writer_most(parameters: PersuasiveParameters, outline: int) -> int:
    """The most requests the Writer gets in an unattended run, not counting retries, and not
    counting the edit loop's own redrafts. The specification states no such bound; this counts
    as Equation 3 does, at the worst case of every limit:

    - the selection: 1;
    - negotiation: at most ``2 N_r + 1`` in each of ``N_s`` attempts (a proposal, a decision
      after each *no* to the thesis, and an ordering before each truths round and one after
      the last *no*), so ``2 N_s N_r + N_s``;
    - the title: 1;
    - at most ``n_max = n_0 + g X_max`` segments, one request each;
    - at most ``n_max + 1`` consultations (Proposition 2), each with a ruling, and each ruling
      with a strengthening rewrite: ``2 (n_max + 1)``;
    - the conclusion: 1;
    - after the draft verdict, at most ``N_v`` revision passes of one request each, and one
      request to name the gaps after a last *no*.
    """
    p = parameters
    most_segments = outline + p.answers_per_question * p.pause_every
    return (
        1
        + 2 * p.max_starts * p.max_rounds
        + p.max_starts
        + 1
        + most_segments
        + 2 * (most_segments + 1)
        + 1
        + p.max_revisions
        + 1
    )


@dataclass(frozen=True)
class Estimate:
    """The figures of one estimate. See the module docstring for what each is."""

    truths: int
    parameters: PersuasiveParameters
    outline: int
    """``n_0``, the starting outline's size (Equation 1)."""
    expected_segments: float
    reader_expected: float
    writer_expected: float
    reader_most: int
    """Proposition 3, for an agreed outline of ``outline`` truths."""
    reader_most_largest: int
    """Proposition 3 if negotiation agrees every truth of the project as the outline."""
    writer_most: int
    writer_most_largest: int

    @property
    def reader_most_with_final_verdict(self) -> int:
        return self.reader_most + 1

    @property
    def most_segments(self) -> int:
        """Proposition 2's bound: ``n_0 + g X_max`` body segments in an unattended run."""
        p = self.parameters
        return self.outline + p.answers_per_question * p.pause_every


def estimate(parameters: PersuasiveParameters, truths: int) -> Estimate:
    """The estimate for a project with ``truths`` truths and a run with ``parameters``.

    Raises ValueError for limits that are out of range (``PersuasiveParameters.problems``).
    """
    outline = parameters.starting_outline_size(truths)
    segments = expected_segments(outline, parameters.accept_rate)
    largest = max(outline, truths)
    return Estimate(
        truths=truths,
        parameters=parameters,
        outline=outline,
        expected_segments=segments,
        reader_expected=reader_expected(segments),
        writer_expected=writer_expected(segments),
        reader_most=reader_most(parameters, outline),
        reader_most_largest=reader_most(parameters, largest),
        writer_most=writer_most(parameters, outline),
        writer_most_largest=writer_most(parameters, largest),
    )


def _plural(n: int, noun: str) -> str:
    return f"{n} {noun}" if n == 1 else f"{n} {noun}s"


def estimate_lines(figures: Estimate, settings: Settings) -> list[str]:
    """The estimate as lines for a person to read: the models, the starting outline, the
    Reader's and the Writer's requests (the most and the expected), and the edit loop."""
    p = figures.parameters
    writer, reader = settings.persuasive_models()
    scorer = settings.scorer
    g, x_max = p.answers_per_question, p.pause_every
    consultations = figures.outline + g * x_max + 1
    lines = [
        "Estimate of the requests this run can make. Working it out sends nothing to any model.",
        "",
        "Models:",
        f"  Writer (writes the article): {writer.model} ({writer.provider}), "
        f"from roles.persuasive_writer = {settings.roles.persuasive_writer}",
        f"  Reader (a simulated person who questions it): {reader.model} ({reader.provider}), "
        f"from roles.reader = {settings.roles.reader}",
        f"  Scoring model (the edit loop's): {scorer.model} ({scorer.provider})",
    ]
    if settings.one_model_plays_both():
        lines.append(
            "  One model plays both the Writer and the Reader. Their requests are separate and "
            "share no context, but two different models test an article better."
        )
    lines += [
        "",
        f"Starting outline: {figures.outline} of the project's {_plural(figures.truths, 'truth')} "
        f"(Equation 1, with a length of {p.length} and an accept rate of {p.accept_rate:g}).",
        f"Expected body segments: {figures.expected_segments:.1f}, which is "
        f"({figures.outline} + {p.accept_rate:g}) / (1 - {p.accept_rate:g}) (Equation 4). The "
        "more of the Reader's questions the Writer accepts, the longer the article.",
        f"Most body segments in an unattended run: {figures.most_segments}, which is "
        f"{figures.outline} + {g} x {x_max}: the starting outline, and {g} for each of the "
        f"{x_max} questions it can accept before the pause (Proposition 2).",
        "",
        "Requests to the Reader (it judges the thesis and the truths, asks its first question "
        "after each segment, and gives a verdict on the draft):",
        f"  At most, in an unattended run: {figures.reader_most}, or "
        f"{figures.reader_most_with_final_verdict} with the verdict on the final text "
        "(Proposition 3):",
        f"    {2 * p.max_starts * p.max_rounds} to agree on a thesis and truths "
        f"(2 x {p.max_starts} attempts x {p.max_rounds} rounds), "
        f"{consultations} questions ({figures.outline} + {g} x {x_max} + 1), and "
        f"{p.max_revisions + 1} verdicts on the draft ({p.max_revisions} revisions + 1).",
        f"  Expected, for one attempt at an agreement: about {figures.reader_expected:.1f} "
        "(Equation 3):",
        f"    {NEGOTIATION_REQUESTS} to agree, {figures.expected_segments + 1:.1f} questions "
        "(one after each segment and one more), and 2 verdicts.",
        "",
        "Requests to the Writer (it proposes, rules on each question, and writes each segment):",
        f"  At most, in an unattended run: {figures.writer_most}. The specification gives no "
        "bound for the Writer. This is counted as Equation 3 counts, at the worst case of "
        "every limit, so it is generous (a ruling and a rewrite at every question).",
        f"  Expected, for one attempt at an agreement: about {figures.writer_expected:.1f} "
        "(Equation 3):",
        f"    {NEGOTIATION_REQUESTS} to agree, {2 * figures.expected_segments:.1f} for a ruling "
        "and a segment on each body segment, and 3 more for the selection, the title and the "
        "conclusion.",
    ]
    if figures.reader_most_largest != figures.reader_most:
        lines += [
            "",
            "Negotiation can agree more truths than the starting outline asks for. If it agreed "
            f"all {figures.truths}, the most would be {figures.reader_most_largest} requests to "
            f"the Reader and {figures.writer_most_largest} to the Writer.",
        ]
    lines += [
        "",
        "The edit loop and the final draft add requests of their own, as they do for every run: "
        "scoring requests to the scoring model, and stitching and humanizing requests to the "
        "Writer's model. No figure is given for them, because it depends on how long the "
        "finished article is, and that is not known until it is written. For scale only: the "
        "base specification (Section 9.3) counts about 270 scoring requests a pass for a "
        f"1,500-word article, and up to {settings.parameters.k_max} reshuffles (k_max), so up to "
        "about 1,350.",
        "",
        "The expected figures are estimates from a model, not measurements; a real run may "
        "differ. The most-figures do not count retries: a reply that cannot be read is asked "
        f"for again up to {settings.parameters.t_max} times, and each is one more request.",
    ]
    if g != 1:
        lines.append(
            f"Equation 4 assumes one answer per question, and answers_per_question is {g} here, "
            "so the expected figures are rough."
        )
    return lines
