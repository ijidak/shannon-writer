"""Stage 1 of the edit loop: measure a structure (specification Sections 2.2, 4.4 and 5.3).

Three components, each implementing its interface in ``shannon_writer.core.interfaces``:

- ``ModelUtilityScorer`` gives every sentence a utility score: how far it moves the reader toward
  their goal, given everything before it, less the attention it costs (ME-2 to ME-4).
- ``ModelDisjointednessScorer`` scores how far one paragraph prepared the reader for the next,
  from 0 (fully expected) to 1 (nothing prepared the reader for it) (ME-5, ME-6).
- ``ModelMeasurer`` runs Algorithm 2: it scores every sentence and every paragraph, attaches the
  scores to a copy of the structure, and computes the derived statistics (ME-7). It also builds
  the pair table the reorder step reads.

Both scorers ask the scoring model (``shannon_writer.models.scoring``), which returns typed,
range-checked answers and caches them. The checks that depend on meaning (IF-1: a reason that
contradicts its score, a named sentence or key point that does not exist) are made here, and a
score that fails one raises ``ScoringFault``. Every word sent to the model is in
``prompts/measure.toml``.

How a sentence is scored. One request per sentence asks four things: its *gain*, a rating from 0
to 4; the *reason* it would be noise (irrelevant, repeats or known); which earlier sentence it
*repeats*, if any; and, for each key point of its section, whether it conveys that point. The
utility is the gain minus 1, the cost of the reader's attention, so it runs from -1 to 3. Above
zero is signal; at zero or below the sentence is noise and takes its reason from the second
question. The reason is chosen from the score, so the two never contradict each other (ME-3).
The title and the headings are scored without a request; see ``ANCHOR_SCORE``. The utility
scale is ``UTILITY_SCALE`` in ``shannon_writer.core.outline``, which the Planner also records as
the metric's scale.

The second look at a key point. A sentence is asked about on its own, so a key point that the
writer spread over two or three sentences is credited to none of them. Before such a key point
is called missing, one more request shows the model the whole section, numbered, and asks
whether its sentences together convey the key point and which one signal sentence carries most
of it. If the answer is yes and names a signal sentence of that section, that sentence is
credited with the key point. A key point is therefore still conveyed by a named signal sentence
(ME-4), and no request is made when nothing is missing. ADR 0016 records this.

How a pair of paragraphs is scored. One request per pair asks for a rating on the scale in the
prompt file (0 to 10 as shipped); the score is the rating divided by the top step, so 0 to 1.

    measurer = ModelMeasurer.from_scoring_model(scoring_model, parameters)
    measurement = measurer.measure(structure, brief, outline)   # Measurement
    table = measurer.pair_table(measurement.structure, brief)   # PairTable

ADR 0010 records the choices the specification leaves open.
"""

from __future__ import annotations

import re
import string
import tomllib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from functools import cache
from importlib import resources
from typing import Any

from shannon_writer.core.brief import Brief
from shannon_writer.core.errors import ScoringFault
from shannon_writer.core.measurement import Measurement, PairTable
from shannon_writer.core.outline import UTILITY_SCALE, Outline
from shannon_writer.core.parameters import Parameters
from shannon_writer.core.structure import (
    Paragraph,
    ParagraphKind,
    Reason,
    Structure,
    UtilityScore,
)
from shannon_writer.models.errors import WriterError
from shannon_writer.models.scoring import Answers, Question, ScoringModel, ScoringRequest

__all__ = [
    "ANCHOR_SCORE",
    "ATTENTION_COST",
    "MIN_DISJOINTEDNESS_STEPS",
    "GAIN_STEPS",
    "UTILITY_VALUES",
    "MeasurePrompts",
    "ModelDisjointednessScorer",
    "ModelMeasurer",
    "ModelUtilityScorer",
]

ATTENTION_COST = 1
"""What reading one sentence costs the reader: utility is gain minus this (Section 2.2)."""

UTILITY_VALUES: tuple[int, ...] = tuple(int(point.value) for point in UTILITY_SCALE)
"""Every utility the Utility Scorer can give: -1, 0, 1, 2, 3 (``core.outline.UTILITY_SCALE``)."""

GAIN_STEPS = len(UTILITY_VALUES)
"""The gain is a whole number from 0 to ``GAIN_STEPS - 1``; utility is gain minus 1."""

if UTILITY_VALUES != tuple(g - ATTENTION_COST for g in range(GAIN_STEPS)):  # pragma: no cover
    raise ImportError("UTILITY_SCALE must be the whole numbers from -1 up, one per gain step")

MIN_DISJOINTEDNESS_STEPS = 3
"""The prompt file's disjointedness scale needs at least this many steps (0, middle, top)."""

ANCHOR_SCORE = UtilityScore(1, Reason.SIGNAL)
"""The score of a title or heading, given without asking the model.

Anchors are fixed by the outline: the Restructurer never moves, prunes, divides or merges them
(RS-5), and the statistics of Section 4.5 count only body sentences. Their score therefore
changes nothing, and asking for it would spend a request per anchor. They get 1, "sets up a
goal-relevant point", and convey no key point. ADR 0010 records this.
"""

_QUESTION_GAIN = "gain"
_QUESTION_REASON = "reason"
_QUESTION_REPEATS = "repeats"
_QUESTION_DISJOINTEDNESS = "disjointedness"
_QUESTION_CONVEYED = "conveyed"
_QUESTION_CARRIER = "carrier"
_NOISE_REASONS: tuple[Reason, ...] = (Reason.IRRELEVANT, Reason.REPEATS, Reason.KNOWN)


def _key_point_question_id(number: int) -> str:
    return f"key_point_{number}"


# ---------------------------------------------------------------------------------------------
# The wording


@dataclass(frozen=True)
class MeasurePrompts:
    """Every word the two scorers send, read from ``prompts/measure.toml``.

    ``MeasurePrompts.load()`` reads the file shipped with the package; ``MeasurePrompts(text)``
    reads wording from a string, for tuning and tests. A file that lacks a field, whose gain
    scale does not have one line per utility value, or whose disjointedness scale has fewer than
    ``MIN_DISJOINTEDNESS_STEPS`` lines, raises ``ValueError``.
    """

    text: str

    def __post_init__(self) -> None:
        data = tomllib.loads(self.text)
        object.__setattr__(self, "_data", data)
        for path in (
            "not_given",
            "utility.instructions",
            "utility.context",
            "utility.key_point_line",
            "utility.no_key_points",
            "utility.no_text",
            "utility.title",
            "utility.heading",
            "utility.numbered_sentence",
            "utility.gain.question",
            "utility.reason.question",
            "utility.repeats.question",
            "utility.repeats.none",
            "utility.key_point.question",
            "second_look.instructions",
            "second_look.context",
            "second_look.heading",
            "second_look.numbered_sentence",
            "second_look.conveyed.question",
            "second_look.carrier.question",
            "second_look.carrier.none",
            "disjointedness.instructions",
            "disjointedness.context",
            "disjointedness.rating.question",
        ):
            if not isinstance(self._get(path), str) or not self._get(path).strip():
                raise ValueError(f"the measure prompt file lacks '{path}'")
        for path, count, exact in (
            ("utility.gain.steps", GAIN_STEPS, True),
            ("disjointedness.rating.steps", MIN_DISJOINTEDNESS_STEPS, False),
        ):
            steps = self._get(path)
            if (
                not isinstance(steps, list)
                or (len(steps) != count if exact else len(steps) < count)
                or not all(isinstance(s, str) and s.strip() for s in steps)
            ):
                need = f"{count}" if exact else f"at least {count}"
                raise ValueError(f"'{path}' in the measure prompt file needs {need} lines")
        for path in ("utility.repeats.none", "second_look.carrier.none"):
            none = self._get(path)
            if none != none.strip() or none.isdigit():
                raise ValueError(f"'{path}' must be a word with no space at either end")

    @classmethod
    def load(cls) -> MeasurePrompts:
        """The wording shipped with the package."""
        return _shipped_prompts()

    def _get(self, path: str) -> Any:
        node: Any = self._data  # type: ignore[attr-defined]
        for part in path.split("."):
            if not isinstance(node, Mapping) or part not in node:
                return None
            node = node[part]
        return node

    def __getitem__(self, path: str) -> Any:
        return self._get(path)

    def fill(self, path: str, **values: Any) -> str:
        """Fill in the ``$placeholders`` of the template at ``path``."""
        return string.Template(self._get(path)).substitute(**values)


@cache
def _shipped_prompts() -> MeasurePrompts:
    path = resources.files("shannon_writer.modes").joinpath("prompts/measure.toml")
    return MeasurePrompts(path.read_text(encoding="utf-8"))


def _answer(text: str, not_given: str) -> str:
    """An answer of the brief for the context: collapsed onto one line, or the "not given" mark."""
    text = " ".join(text.split())
    return text or not_given


def _same_words(first: str, second: str) -> bool:
    """Whether two texts are word for word the same, ignoring only spacing and line breaks."""
    return first.split() == second.split()


def _fault(what: str, exc: BaseException) -> ScoringFault:
    return ScoringFault(f"{what}: {exc}")


# ---------------------------------------------------------------------------------------------
# The Utility Scorer


@dataclass(frozen=True)
class _UtilityPlan:
    """One sentence's request and what is needed to read its answers."""

    sentence_id: str
    request: ScoringRequest
    earlier: tuple[str, ...]  # earlier body sentence ids; label "n" names earlier[n - 1]
    key_points: tuple[str, ...]  # the section's key point ids; question n asks about [n - 1]


@dataclass(frozen=True)
class _SecondLook:
    """The request that looks once more for one key point, with its whole section in view."""

    key_point: str
    request: ScoringRequest
    signals: Mapping[str, str]  # the offered label of each signal sentence of the section -> id


class ModelUtilityScorer:
    """Scores every sentence with one request each, sent as one parallel batch (ME-2 to ME-4).

    A ``UtilityScorer`` (``shannon_writer.core.interfaces``). Takes the scoring model and,
    optionally, the wording; ``score`` takes only what changes from call to call.

    A key point that no signal sentence was credited with gets a second look, one request with
    its whole section in view, before it is left missing; see ``second_looks``.
    """

    def __init__(self, model: ScoringModel, prompts: MeasurePrompts | None = None):
        self.model = model
        self.prompts = prompts or MeasurePrompts.load()

    # ------------------------------------------------------------------ the interface

    def score(
        self, structure: Structure, brief: Brief, outline: Outline
    ) -> dict[str, UtilityScore]:
        """Score every sentence of ``structure``; return the scores by sentence identifier.

        Body sentences are asked about, all in one ``ask_many`` batch, since each score depends
        only on the text before the sentence, which does not change during a measurement.
        Titles and headings get ``ANCHOR_SCORE`` without a request. Then every key point that
        no signal sentence was credited with gets its second look, as a second batch. Raises
        ``ScoringFault`` naming the sentence or the key point if the model gives no usable
        answer.
        """
        plans = self.plans(structure, brief, outline)
        results = self.model.ask_many([plan.request for plan in plans], return_exceptions=True)
        scores: dict[str, UtilityScore] = {}
        for plan, result in zip(plans, results, strict=True):
            if isinstance(result, WriterError):
                raise _fault(f"utility of sentence {plan.sentence_id}", result) from result
            if isinstance(result, BaseException):
                raise result
            scores[plan.sentence_id] = self.read(plan, result)
        self._look_again(structure, brief, outline, scores)
        for paragraph in structure.paragraphs:
            if paragraph.is_anchor:
                for sentence in structure.sentences_of(paragraph):
                    scores[sentence.id] = ANCHOR_SCORE
        return {s.id: scores[s.id] for s in structure.sentences}

    # ------------------------------------------------------------------ the second look

    def _look_again(
        self,
        structure: Structure,
        brief: Brief,
        outline: Outline,
        scores: dict[str, UtilityScore],
    ) -> None:
        """Credit, in ``scores``, each uncredited key point that its section conveys as a whole."""
        looks = self.second_looks(structure, brief, outline, scores)
        if not looks:
            return
        results = self.model.ask_many([look.request for look in looks], return_exceptions=True)
        for look, result in zip(looks, results, strict=True):
            if isinstance(result, WriterError):
                raise _fault(f"second look at key point {look.key_point}", result) from result
            if isinstance(result, BaseException):
                raise result
            sentence_id = self.read_second_look(look, result)
            if sentence_id is not None:
                score = scores[sentence_id]
                scores[sentence_id] = replace(
                    score, key_points=(*score.key_points, look.key_point)
                )

    def second_looks(
        self,
        structure: Structure,
        brief: Brief,
        outline: Outline,
        scores: Mapping[str, UtilityScore],
    ) -> list[_SecondLook]:
        """One request for every key point that no signal sentence was credited with.

        They come in outline order. A section with no signal sentence gets no request, since
        there is no sentence its key points could be credited to. The list is empty when
        nothing is missing.
        """
        credited = {
            point for score in scores.values() if score.utility > 0 for point in score.key_points
        }
        prompts = self.prompts
        not_given = prompts["not_given"]
        looks: list[_SecondLook] = []
        for index, section in enumerate(outline.sections):
            missing = [point for point in section.key_points if point.id not in credited]
            if not missing:
                continue
            heading = " ".join(section.heading.split())
            blocks = [prompts.fill("second_look.heading", heading=heading)]
            signals: dict[str, str] = {}
            number = 0
            for paragraph in structure.paragraphs:
                if paragraph.section != index or paragraph.is_anchor:
                    continue
                lines = []
                for sentence in structure.sentences_of(paragraph):
                    number += 1
                    lines.append(
                        prompts.fill(
                            "second_look.numbered_sentence", number=number, sentence=sentence.text
                        )
                    )
                    score = scores.get(sentence.id)
                    if score is not None and score.utility > 0:
                        signals[str(number)] = sentence.id
                blocks.append(" ".join(lines))
            if not signals:
                continue
            questions = [
                Question.yes_no(_QUESTION_CONVEYED, prompts["second_look.conveyed.question"]),
                Question.choice(
                    _QUESTION_CARRIER,
                    prompts["second_look.carrier.question"],
                    [*signals, prompts["second_look.carrier.none"]],
                ),
            ]
            for point in missing:
                context = prompts.fill(
                    "second_look.context",
                    form=_answer(brief.form, not_given),
                    reader=_answer(brief.reader, not_given),
                    goal=_answer(brief.reader_goal, not_given),
                    key_point=_answer(point.statement, not_given),
                    text="\n\n".join(blocks),
                )
                request = ScoringRequest(prompts["second_look.instructions"], context, questions)
                looks.append(_SecondLook(point.id, request, signals))
        return looks

    def read_second_look(
        self, look: _SecondLook, answers: Answers | Mapping[str, Any]
    ) -> str | None:
        """The identifier of the signal sentence to credit with the key point, or ``None``.

        ``None`` when the model says the section does not convey the key point, or names no
        sentence. A named sentence that is not one of the section's signal sentences is a
        ``ScoringFault`` (GL-3, IF-1).
        """
        where = f"second look at key point {look.key_point}"
        conveyed = answers.get(_QUESTION_CONVEYED)
        if not isinstance(conveyed, bool):
            raise ScoringFault(f"{where}: no yes or no for whether the section conveys it")
        label = answers.get(_QUESTION_CARRIER)
        if label == self.prompts["second_look.carrier.none"]:
            return None
        if not isinstance(label, str) or label not in look.signals:
            raise ScoringFault(
                f"{where}: the sentence named is not one of the section's signal sentences"
            )
        return look.signals[label] if conveyed else None

    # ------------------------------------------------------------------ building the requests

    def plans(self, structure: Structure, brief: Brief, outline: Outline) -> list[_UtilityPlan]:
        """The request for every body sentence, in reading order."""
        plans: list[_UtilityPlan] = []
        blocks: list[str] = []  # the text before the sentence, one block per finished paragraph
        earlier: list[str] = []  # earlier body sentence ids, in reading order
        for paragraph in structure.paragraphs:
            sentences = structure.sentences_of(paragraph)
            if paragraph.is_anchor:
                blocks.append(self._anchor_line(paragraph, " ".join(s.text for s in sentences)))
                continue
            section = self._section(outline, paragraph)
            current: list[str] = []  # the numbered sentences of this paragraph read so far
            for sentence in sentences:
                text = "\n\n".join([*blocks, " ".join(current)] if current else blocks)
                plan = self._plan(
                    sentence.id, sentence.text, text, tuple(earlier), section, brief, outline
                )
                plans.append(plan)
                earlier.append(sentence.id)
                current.append(
                    self.prompts.fill(
                        "utility.numbered_sentence", number=len(earlier), sentence=sentence.text
                    )
                )
            blocks.append(" ".join(current))
        return plans

    def _anchor_line(self, paragraph: Paragraph, text: str) -> str:
        if paragraph.kind is ParagraphKind.TITLE:
            return self.prompts.fill("utility.title", title=text)
        return self.prompts.fill("utility.heading", heading=text)

    @staticmethod
    def _section(outline: Outline, paragraph: Paragraph) -> int:
        if not 0 <= paragraph.section < len(outline.sections):
            raise ScoringFault(
                f"paragraph {paragraph.id} is in section {paragraph.section}, "
                f"but the outline has {len(outline.sections)} section(s)"
            )
        return paragraph.section

    def _plan(
        self,
        sentence_id: str,
        sentence: str,
        text: str,
        earlier: tuple[str, ...],
        section: int,
        brief: Brief,
        outline: Outline,
    ) -> _UtilityPlan:
        prompts = self.prompts
        not_given = prompts["not_given"]
        points = outline.sections[section].key_points
        point_lines = "\n".join(
            prompts.fill(
                "utility.key_point_line", number=n, statement=_answer(p.statement, not_given)
            )
            for n, p in enumerate(points, start=1)
        )
        context = prompts.fill(
            "utility.context",
            form=_answer(brief.form, not_given),
            reader=_answer(brief.reader, not_given),
            goal=_answer(brief.reader_goal, not_given),
            metric=_answer(outline.metric.statement, not_given),
            knows=_answer(brief.reader_knows, not_given),
            wants=_answer(brief.reader_wants, not_given),
            key_points=point_lines or prompts["utility.no_key_points"],
            text=text or prompts["utility.no_text"],
            sentence=sentence,
        )
        questions = [
            Question.rating(
                _QUESTION_GAIN,
                prompts["utility.gain.question"],
                list(enumerate(prompts["utility.gain.steps"])),
            ),
            Question.choice(
                _QUESTION_REASON,
                prompts["utility.reason.question"],
                [reason.value for reason in _NOISE_REASONS],
            ),
        ]
        if earlier:  # with nothing before it, there is nothing to repeat
            labels = [str(n) for n in range(1, len(earlier) + 1)]
            labels.append(prompts["utility.repeats.none"])
            questions.append(
                Question.choice(_QUESTION_REPEATS, prompts["utility.repeats.question"], labels)
            )
        for number in range(1, len(points) + 1):
            questions.append(
                Question.yes_no(
                    _key_point_question_id(number),
                    prompts.fill("utility.key_point.question", number=number),
                )
            )
        return _UtilityPlan(
            sentence_id=sentence_id,
            request=ScoringRequest(prompts["utility.instructions"], context, questions),
            earlier=earlier,
            key_points=tuple(point.id for point in points),
        )

    # ------------------------------------------------------------------ reading the answers

    def read(self, plan: _UtilityPlan, answers: Answers | Mapping[str, Any]) -> UtilityScore:
        """Turn one sentence's answers into its score, checking them first (GL-3, IF-1)."""
        where = f"utility of sentence {plan.sentence_id}"
        gain = answers.get(_QUESTION_GAIN)
        if isinstance(gain, bool) or not isinstance(gain, int) or not 0 <= gain < GAIN_STEPS:
            top = GAIN_STEPS - 1
            raise ScoringFault(f"{where}: the gain is not a whole number from 0 to {top}")
        utility = gain - ATTENTION_COST
        repeats: str | None = None
        key_points: tuple[str, ...] = ()
        if utility > 0:
            reason = Reason.SIGNAL
            for number, point in enumerate(plan.key_points, start=1):
                conveyed = answers.get(_key_point_question_id(number))
                if not isinstance(conveyed, bool):
                    raise ScoringFault(f"{where}: no yes or no for key point {number}")
                if conveyed:
                    key_points += (point,)
        else:
            label = answers.get(_QUESTION_REASON)
            reason = next((r for r in _NOISE_REASONS if r.value == label), None)
            if reason is None:
                raise ScoringFault(f"{where}: the reason is not one of the offered labels")
            if reason is Reason.REPEATS:
                repeats = self._repeated(plan, answers.get(_QUESTION_REPEATS), where)
                if repeats is None:  # "repeats", but no earlier sentence named
                    reason = Reason.IRRELEVANT
        score = UtilityScore(utility, reason, repeats=repeats, key_points=key_points)
        problems = score.problems(earlier_sentences=plan.earlier, key_points=plan.key_points)
        if utility not in UTILITY_VALUES:  # pragma: no cover - ruled out by the gain check
            problems.append(f"utility {utility} is not on the scale")
        if problems:  # pragma: no cover - ruled out by construction; kept as the IF-1 check
            raise ScoringFault(f"{where}: " + "; ".join(problems))
        return score

    def _repeated(self, plan: _UtilityPlan, label: Any, where: str) -> str | None:
        """The identifier of the repeated sentence that ``label`` names, or ``None``."""
        if label is None or label == self.prompts["utility.repeats.none"]:
            return None
        if not isinstance(label, str) or not re.fullmatch(r"[1-9][0-9]*", label):
            raise ScoringFault(f"{where}: the repeated sentence is not one of the offered numbers")
        number = int(label)
        if number > len(plan.earlier):
            raise ScoringFault(f"{where}: it repeats sentence {number}, which does not precede it")
        return plan.earlier[number - 1]


# ---------------------------------------------------------------------------------------------
# The Disjointedness Scorer


class ModelDisjointednessScorer:
    """Scores how far one text prepared the reader for the next (Section 4.4, ME-5, ME-6).

    A ``DisjointednessScorer`` (``shannon_writer.core.interfaces``). The request holds only the
    form, the reader's goal and the title from the brief, and the two texts: never where they
    sit in the work, so equal pairs give equal requests and the scoring model's cache answers
    the repeats.
    """

    def __init__(self, model: ScoringModel, prompts: MeasurePrompts | None = None):
        self.model = model
        self.prompts = prompts or MeasurePrompts.load()

    def score(self, pairs: Sequence[tuple[str, str]], brief: Brief) -> list[float]:
        """Return one score in [0, 1] for each ``(first, second)`` pair, in order.

        A pair whose second text is word for word the first scores 0 without a request (ME-6).
        The rest go to the model as one parallel batch, each distinct pair once. Raises
        ``ScoringFault`` if a score could not be obtained.
        """
        pairs = [(first, second) for first, second in pairs]
        distinct: dict[tuple[str, str], int] = {}  # pair -> index of its request
        first_use: list[int] = []  # request index -> index of the first pair that needs it
        requests: list[ScoringRequest] = []
        for index, pair in enumerate(pairs):
            if not _same_words(*pair) and pair not in distinct:
                distinct[pair] = len(requests)
                first_use.append(index)
                requests.append(self.request(pair[0], pair[1], brief))
        results = self.model.ask_many(requests, return_exceptions=True)
        values: list[float] = []
        for request_index, result in enumerate(results):
            if isinstance(result, WriterError):
                where = f"disjointedness of pair {first_use[request_index] + 1}"
                raise _fault(where, result) from result
            if isinstance(result, BaseException):
                raise result
            values.append(self.read(result))
        return [0.0 if _same_words(*pair) else values[distinct[pair]] for pair in pairs]

    def request(self, first: str, second: str, brief: Brief) -> ScoringRequest:
        """The request for one pair: the two texts and the form, goal and title of the brief."""
        prompts = self.prompts
        not_given = prompts["not_given"]
        context = prompts.fill(
            "disjointedness.context",
            form=_answer(brief.form, not_given),
            goal=_answer(brief.reader_goal, not_given),
            title=_answer(brief.title, not_given),
            first=first,
            second=second,
        )
        question = Question.rating(
            _QUESTION_DISJOINTEDNESS,
            prompts["disjointedness.rating.question"],
            list(enumerate(prompts["disjointedness.rating.steps"])),
        )
        return ScoringRequest(prompts["disjointedness.instructions"], context, [question])

    @property
    def steps(self) -> int:
        """The number of steps of the disjointedness scale, from the prompt file."""
        return len(self.prompts["disjointedness.rating.steps"])

    def read(self, answers: Answers | Mapping[str, Any]) -> float:
        """The score from one answer: the rating over the top step, checked to be in [0, 1]."""
        rating = answers.get(_QUESTION_DISJOINTEDNESS)
        top = self.steps - 1
        if isinstance(rating, bool) or not isinstance(rating, int) or not 0 <= rating <= top:
            raise ScoringFault(f"disjointedness: the rating is not a whole number from 0 to {top}")
        return rating / top


# ---------------------------------------------------------------------------------------------
# The Measurer


class ModelMeasurer:
    """Stage 1 of the edit loop (Section 5.3, Algorithm 2), and the reorder step's pair table.

    A ``Measurer`` (``shannon_writer.core.interfaces``). Takes a Utility Scorer, a
    Disjointedness Scorer and the run's ``Parameters``; ``from_scoring_model`` builds the two
    scorers of this module over one scoring model. Every score a scorer returns is checked
    before it is used (GL-3, IF-1), so other scorers can be plugged in safely.
    """

    def __init__(
        self,
        utility: Any,
        disjointedness: Any,
        parameters: Parameters | None = None,
    ):
        self.utility = utility
        self.disjointedness = disjointedness
        self.parameters = parameters or Parameters()

    @classmethod
    def from_scoring_model(
        cls,
        model: ScoringModel,
        parameters: Parameters | None = None,
        prompts: MeasurePrompts | None = None,
    ) -> ModelMeasurer:
        """A Measurer whose two scorers ask ``model``."""
        return cls(
            ModelUtilityScorer(model, prompts),
            ModelDisjointednessScorer(model, prompts),
            parameters,
        )

    # ------------------------------------------------------------------ measure

    def measure(self, structure: Structure, brief: Brief, outline: Outline) -> Measurement:
        """Score every sentence and paragraph and return the measurement (Algorithm 2).

        The given structure is not changed (ME-7): ``Measurement.structure`` is a copy with the
        scores attached. The title's disjointedness is 1 (ME-5); every other paragraph is scored
        against the paragraph before it. Raises ``ScoringFault`` if a score could not be
        obtained or fails its checks.
        """
        paragraphs = structure.paragraphs
        if not paragraphs or paragraphs[0].kind is not ParagraphKind.TITLE:
            raise ScoringFault("the structure does not start with its title (Invariant 2)")

        utility = self.utility.score(structure, brief, outline)
        self._check_utility(structure, outline, utility)

        title, later = paragraphs[0], paragraphs[1:]
        pairs = [
            (structure.text_of(before), structure.text_of(after))
            for before, after in zip(paragraphs, later, strict=False)
        ]
        scores = self._score_pairs(pairs, self._pair_brief(structure, brief))
        disjointedness = {title.id: 1.0}
        disjointedness.update((p.id, value) for p, value in zip(later, scores, strict=True))

        scored = structure.with_scores(utility, disjointedness)
        try:
            return Measurement.of(scored, outline, self.parameters)
        except ValueError as exc:  # pragma: no cover - every score was attached above
            raise ScoringFault(f"the measurement could not be computed: {exc}") from exc

    # ------------------------------------------------------------------ the pair table

    def pair_table(self, structure: Structure, brief: Brief) -> PairTable:
        """Score every link the reorder step may create, as one parallel batch.

        For each section: every ordered pair of its body paragraphs, the link from its anchor to
        each of them, and from each of them to the next anchor. The table holds exactly
        ``PairTable.required_pairs(structure)``. The links of the current order were already
        asked for by ``measure``, so the scoring model's cache answers those.
        """
        required = PairTable.required_pairs(structure)
        texts = {p.id: structure.text_of(p) for p in structure.paragraphs}
        pairs = [(texts[a], texts[b]) for a, b in required]
        scores = self._score_pairs(pairs, self._pair_brief(structure, brief))
        return PairTable(dict(zip(required, scores, strict=True)))

    # ------------------------------------------------------------------ checks

    def _score_pairs(self, pairs: Sequence[tuple[str, str]], brief: Brief) -> list[float]:
        if not pairs:
            return []
        scores = list(self.disjointedness.score(pairs, brief))
        if len(scores) != len(pairs):
            raise ScoringFault(
                f"the Disjointedness Scorer gave {len(scores)} score(s) for {len(pairs)} pair(s)"
            )
        for index, value in enumerate(scores, start=1):
            if isinstance(value, bool) or not isinstance(value, int | float) or not 0 <= value <= 1:
                raise ScoringFault(f"disjointedness of pair {index}: {value!r} is not in [0, 1]")
        return [float(value) for value in scores]

    @staticmethod
    def _pair_brief(structure: Structure, brief: Brief) -> Brief:
        """The brief the disjointedness requests see, with the title as the work has it.

        The specification's prior knowledge c0 is the form, the goal and the title (Section
        4.4). The title in the work is the one the reader reads, and the brief's own title is
        optional, so the work's title is used.
        """
        titles = [p for p in structure.paragraphs if p.kind is ParagraphKind.TITLE]
        if not titles:
            return brief
        return replace(brief, title=structure.text_of(titles[0]))

    @staticmethod
    def _check_utility(
        structure: Structure, outline: Outline, utility: Mapping[str, UtilityScore]
    ) -> None:
        """Check every utility score before it is used (GL-3, IF-1)."""
        ids = [s.id for s in structure.sentences]
        missing = [i for i in ids if i not in utility]
        if missing:
            raise ScoringFault(f"no utility score for sentence(s) {', '.join(missing)}")
        unknown = sorted(set(utility) - set(ids))
        if unknown:
            raise ScoringFault(f"utility scores for unknown sentence(s) {', '.join(unknown)}")
        key_points = {point.id for point in outline.key_points}
        for position, sentence_id in enumerate(ids):
            score = utility[sentence_id]
            if not isinstance(score, UtilityScore):
                raise ScoringFault(f"utility of sentence {sentence_id}: not a utility score")
            problems = score.problems(earlier_sentences=ids[:position], key_points=key_points)
            if score.utility not in UTILITY_VALUES:
                problems.append(
                    f"utility {score.utility} is not on the scale "
                    f"({', '.join(str(v) for v in UTILITY_VALUES)})"
                )
            if problems:
                raise ScoringFault(f"utility of sentence {sentence_id}: " + "; ".join(problems))
