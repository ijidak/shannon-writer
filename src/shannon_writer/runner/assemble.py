"""Build the real components of a run from the settings, and count what each model used.

``build_components(settings, cache_path)`` reads the settings (``shannon_writer.config``) and
returns a :class:`Components`: one Writer per configured writing model, the scoring model with
its answer cache at ``cache_path``, and the Planner, Drafter, Measurer and Finalizer built over
them, each on the writer its role names. ``Components.controller()`` hands them to a
``Controller`` the way ADR 0012 asks:

- ``scoring_retries=0``, because ``ModelMeasurer`` already retries each request through the
  scoring model, so no request is tried more often than IF-4 allows;
- a Planner built with ``r_max = 0``, because the Controller drives the re-plans itself
  (``Components.planner`` keeps the real ``r_max`` for planning done before a run, when the
  outline is shown for approval);
- ``outline_check=check_outline``, so PL-5 and PL-6 are checked in one place;
- ``usage=``, so the report carries real request and token counts.

With review on (``review.enabled`` and a second writer, ADR 0017), the Planners, the Drafter and
the Finalizer are the reviewing wrappers of ``shannon_writer.modes.review``, at the stages
``review.stages`` names, all writing to one ``Components.review_log``. The Measurer is never
wrapped, so no review can happen inside the edit loop.

Every Writer is wrapped in a :class:`TrackedWriter`, which counts requests and tokens and keeps
the last failure of each kind. ``Components.problems()`` turns those failures into plain
sentences that say what to do next, such as "The scoring model rejected the key. Run `shannon
doctor`.". Nothing here prints, and nothing here ever holds a key in a message.

``Components.assemble`` takes Writers and a scoring model directly, so tests pass
``FakeWriter`` and ``FakeScoringModel`` and get exactly the wiring a real run uses.
"""

from __future__ import annotations

import dataclasses
import json
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from shannon_writer.config.settings import ONE_MODEL_NOTE, ROLE_FALLBACK_NOTE, Settings
from shannon_writer.core.brief import Brief
from shannon_writer.core.controller import Controller, FinalDraft
from shannon_writer.core.errors import Fault
from shannon_writer.core.interfaces import Drafter, Measurer
from shannon_writer.core.measurement import Measurement, PairTable
from shannon_writer.core.outline import KeyPoint, Outline, OutlineSection
from shannon_writer.core.parameters import Parameters
from shannon_writer.core.segmenter import MarkdownSegmenter
from shannon_writer.core.structure import Structure
from shannon_writer.models import (
    AuthenticationError,
    InsufficientCreditError,
    InvalidJSONError,
    NetworkError,
    RateLimitError,
    RequestError,
    ScoringModel,
    UnavailableError,
    UnknownModelError,
    Writer,
    WriterError,
    WriterReply,
    WriterStream,
    build_scoring_model,
    build_writer,
)
from shannon_writer.models.errors import redact
from shannon_writer.models.writer import MessagesLike
from shannon_writer.modes.drafter import ModelDrafter
from shannon_writer.modes.finalize import Finalizer, ModelHumanizer, ModelStitcher
from shannon_writer.modes.measure import ModelMeasurer
from shannon_writer.modes.planner import ModelPlanner, check_outline
from shannon_writer.modes.review import (
    STAGES,
    Listener,
    ModelReviewer,
    ReviewingDrafter,
    ReviewingFinalizer,
    ReviewingPlanner,
    ReviewLog,
)

__all__ = [
    "DEFERRED_NOTE",
    "JOBS",
    "PERSUASIVE_JOBS",
    "SCORING_MAX_TOKENS",
    "Components",
    "DeferredFinal",
    "MemoDrafter",
    "MemoMeasurer",
    "ModelUsage",
    "ReviewSetup",
    "SetupProblem",
    "TrackedWriter",
    "build_components",
    "explain_failure",
]

JOBS: tuple[str, ...] = ("planner", "drafter", "stitcher", "humanizer")
"""The jobs a writing model does in a run, each on the writer its ``roles`` setting names."""

PERSUASIVE_JOBS: tuple[str, ...] = ("persuasive_writer", "reader")
"""The two jobs of the persuasive type: the Writer, and the simulated Reader. They are named in
the usage table only when the run is persuasive (``Components.persuasive``)."""

SCORING_MAX_TOKENS = 4096
"""Output limit of one scoring request: the answer is a few words, but a model that thinks
before it answers needs the room."""

PLANNER_MAX_TOKENS = 8192
"""Output limit of one planning request, with room for a model that thinks first."""

REVIEWER_MAX_TOKENS = 8192
"""Output limit of one review request, with room for a model that thinks first."""

SLOT_LABELS = {"primary": "primary writer", "secondary": "secondary writer"}
_PLAYER_NAMES = {"persuasive_writer": "Writer", "reader": "Reader"}
SCORER_LABEL = "scoring model"

DEFERRED_NOTE = (
    "Final draft mode has not run: this text is the edited work as it stands, not stitched or "
    "humanized."
)
"""The note of a run whose final draft was put off (``/edit`` without ``/final``)."""


@dataclass(frozen=True)
class ReviewSetup:
    """Review by a second writer, as a run should do it (the ``review`` settings, ADR 0017)."""

    stages: tuple[str, ...] = ("outline", "draft")
    """Any of ``outline``, ``draft`` and ``final``."""
    rounds: int = 1
    """Most critique-and-revise rounds per stage."""
    slot: str = "secondary"
    """The writer that reviews: ``roles.reviewer``."""


NO_REVIEWER_NOTE = (
    "Review is on, but no second writer is configured, so this run goes on without review. "
    "Set writers.secondary (shannon setup, or /model secondary <provider> <model>) to turn it on."
)


class SetupProblem(Exception):
    """The components could not be built. The message is a plain sentence with what to do."""


# ====================================================================== counting and failures


class TrackedWriter(Writer):
    """A Writer that counts what passes through it and remembers how it failed.

    ``requests`` counts calls to ``write`` and ``stream`` (the Writer's own retries of a rate
    limit are inside one call). ``input_tokens`` and ``output_tokens`` add up what the provider
    reported. ``failures`` holds the last error of each kind, except a reply that was not valid
    JSON, which the caller asks for again. Safe to use from several threads.
    """

    def __init__(self, inner: Writer, label: str = "") -> None:
        self.inner = inner
        self.label = label or "writing model"
        self.provider = inner.provider
        self.model = inner.model
        self._lock = threading.Lock()
        self.requests = 0
        self.input_tokens = 0
        self.output_tokens = 0
        self.failures: dict[type, WriterError] = {}

    def _count(self, reply: WriterReply | None) -> None:
        if reply is None:
            return
        with self._lock:
            self.input_tokens += reply.input_tokens or 0
            self.output_tokens += reply.output_tokens or 0

    def _started(self) -> None:
        with self._lock:
            self.requests += 1

    def _failed(self, error: WriterError) -> None:
        if isinstance(error, InvalidJSONError):
            return
        with self._lock:
            self.failures[type(error)] = error

    def write(
        self,
        system: str,
        messages: MessagesLike,
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
        json_schema: Mapping[str, Any] | None = None,
    ) -> WriterReply:
        self._started()
        try:
            reply = self.inner.write(
                system,
                messages,
                temperature=temperature,
                max_tokens=max_tokens,
                json_schema=json_schema,
            )
        except WriterError as error:
            self._failed(error)
            raise
        self._count(reply)
        return reply

    def stream(
        self,
        system: str,
        messages: MessagesLike,
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
        json_schema: Mapping[str, Any] | None = None,
    ) -> WriterStream:
        self._started()
        try:
            inner = self.inner.stream(
                system,
                messages,
                temperature=temperature,
                max_tokens=max_tokens,
                json_schema=json_schema,
            )
        except WriterError as error:
            self._failed(error)
            raise

        def pieces():
            try:
                yield from inner
            except WriterError as error:
                self._failed(error)
                raise

        def finish(_text: str) -> WriterReply:
            reply = inner.reply
            assert reply is not None  # the inner stream has just ended
            self._count(reply)
            return reply

        return WriterStream(pieces(), finish)

    def close(self) -> None:
        self.inner.close()


def explain_failure(error: BaseException, who: str, model: str = "") -> str:
    """One plain sentence about a model's failure, ending with what to do next. Never a key."""
    name = f" ({model})" if model else ""
    if isinstance(error, AuthenticationError):
        return f"The {who} rejected the key. Run `shannon doctor`."
    if isinstance(error, InsufficientCreditError):
        return (
            f"The {who}'s account is out of credit. Add credit, or choose another model with "
            "`shannon setup`."
        )
    if isinstance(error, UnknownModelError):
        return (
            f"The provider does not know the {who}'s model{name}. Choose another with "
            "`shannon setup`."
        )
    if isinstance(error, RateLimitError):
        return f"The {who} is rate limiting requests. Wait a minute, then try again."
    if isinstance(error, UnavailableError):
        return (
            f"The {who}'s provider is busy or down. Try again in a few minutes, or run "
            "`shannon doctor`."
        )
    if isinstance(error, NetworkError):
        return (
            f"The {who} could not be reached. Check the internet connection, then run "
            "`shannon doctor`."
        )
    detail = redact(str(error), limit=160)
    if isinstance(error, RequestError):
        return f"The {who} refused a request ({detail}). Run `shannon doctor`."
    return f"The {who} failed ({detail}). Run `shannon doctor`."


@dataclass(frozen=True)
class ModelUsage:
    """What one model used in a run, for the report."""

    label: str
    """``primary writer``, ``secondary writer`` or ``scoring model``."""
    provider: str
    model: str
    jobs: tuple[str, ...]
    """What it did: some of planner, drafter, stitcher, humanizer; or scoring."""
    requests: int
    input_tokens: int
    output_tokens: int
    cache_hits: int = 0
    """Scoring only: questions answered from the run's answer cache, with no request sent."""

    @property
    def key(self) -> str:
        """The prefix of this model's entries in ``Report.counts``, such as ``scorer``."""
        return {"scoring model": "scorer"}.get(self.label, self.label.replace(" ", "_"))


# ====================================================================== running in two steps


class DeferredFinal:
    """A finalizer that puts the final draft off: it returns the edited work as it stands.

    ``/edit`` hands it to the Controller so the edit loop can be run, and shown, on its own. The
    run it ends is a complete record whose text is the edited structure written out, with
    ``DEFERRED_NOTE`` saying so. ``/final`` then runs the piece again with the real Finalizer,
    over a :class:`MemoMeasurer` and a :class:`MemoDrafter`, so the loop repeats itself exactly.
    """

    def __init__(self, segmenter: MarkdownSegmenter) -> None:
        self.segmenter = segmenter

    def __call__(
        self, structure: Structure, measurement: Measurement, brief: Brief, outline: Outline
    ) -> FinalDraft:
        return FinalDraft(self.segmenter.render(structure), measurement, (DEFERRED_NOTE,))


def _structure_key(structure: Structure) -> str:
    return json.dumps(structure.without_scores().to_dict(), sort_keys=True, ensure_ascii=False)


class _Memo:
    """Answers remembered by key, faults included, so a second run repeats the first."""

    def __init__(self) -> None:
        self._answers: dict[Any, tuple[bool, Any]] = {}

    def get(self, key: Any, make: Callable[[], Any]) -> Any:
        if key not in self._answers:
            try:
                self._answers[key] = (True, make())
            except Fault as fault:
                self._answers[key] = (False, fault)
        ok, answer = self._answers[key]
        if not ok:
            raise answer
        return answer


class MemoMeasurer:
    """A Measurer that gives the same answer (or the same fault) for the same structure.

    It lets the edit loop be run a second time, to add the final draft, without asking the
    scoring model again and without the loop taking a different path.
    """

    def __init__(self, inner: Measurer) -> None:
        self.inner = inner
        self._measurements = _Memo()
        self._tables = _Memo()

    def measure(self, structure: Structure, brief: Brief, outline: Outline) -> Measurement:
        return self._measurements.get(
            _structure_key(structure), lambda: self.inner.measure(structure, brief, outline)
        )

    def pair_table(self, structure: Structure, brief: Brief) -> PairTable:
        return self._tables.get(
            _structure_key(structure), lambda: self.inner.pair_table(structure, brief)
        )


class MemoDrafter:
    """A Drafter whose redrafts repeat: the same key points in the same text give the same
    paragraphs. ``draft`` is passed straight through."""

    def __init__(self, inner: Drafter) -> None:
        self.inner = inner
        self._redrafts = _Memo()

    def draft(self, outline: Outline, brief: Brief, feedback: Sequence[str] = ()) -> str:
        return self.inner.draft(outline, brief, feedback)

    def redraft(
        self,
        key_points: Sequence[KeyPoint],
        section: OutlineSection,
        surrounding_text: str,
        brief: Brief,
    ) -> str:
        key = (tuple(point.id for point in key_points), section.heading, surrounding_text)
        return self._redrafts.get(
            key, lambda: self.inner.redraft(key_points, section, surrounding_text, brief)
        )


# ====================================================================== the components


@dataclass
class Components:
    """Everything a run needs, built once per piece. Build with ``assemble`` or
    ``build_components``."""

    parameters: Parameters
    writers: dict[str, TrackedWriter]
    """The writing models by slot: ``primary`` and, when configured, ``secondary``."""
    roles: dict[str, str]
    """Which slot does each job of ``JOBS``, and each of ``PERSUASIVE_JOBS``."""
    persuasive_writer: TrackedWriter
    """The model that plays the Writer of a persuasive run: the slot ``roles.persuasive_writer``
    names. The same object as the slot's entry in ``writers``, so its counts are the slot's."""
    reader: TrackedWriter
    """The model that plays the simulated Reader of a persuasive run: the slot ``roles.reader``
    names. When that slot is the second writer and none is configured, the primary writer."""
    scoring: ScoringModel
    planner: ModelPlanner | ReviewingPlanner
    """Re-plans by itself up to ``r_max`` times: for planning before a run."""
    run_planner: ModelPlanner | ReviewingPlanner
    """Built with ``r_max = 0``: for the Controller, which drives the re-plans (ADR 0012)."""
    drafter: ModelDrafter | ReviewingDrafter
    measurer: ModelMeasurer
    segmenter: MarkdownSegmenter
    finalizer: Finalizer | ReviewingFinalizer
    notes: tuple[str, ...] = ()
    """Things the user should be told once, such as that review was asked for and cannot run."""
    scoring_writer: TrackedWriter | None = None
    review_log: ReviewLog | None = None
    """What the reviewer said, when review is on; ``None`` when it is off (ADR 0017)."""
    review_requested: bool = False
    """Review was asked for, whether or not it could run."""
    persuasive: bool = False
    """The run is persuasive: the usage table names the Writer and the Reader as jobs."""
    persuasive_notes: tuple[str, ...] = ()
    """What a persuasive run records about who plays the Writer and the Reader: that one model
    plays both, and why. Empty when two models play them. Kept apart from ``notes`` so that a
    run that is not persuasive never shows it."""
    _memo: tuple[MemoMeasurer, MemoDrafter] | None = field(default=None, repr=False)

    # ------------------------------------------------------------------ building

    @classmethod
    def assemble(
        cls,
        writers: Mapping[str, Writer],
        scoring: ScoringModel,
        parameters: Parameters | None = None,
        *,
        roles: Mapping[str, str] | None = None,
        prompts_dir: str | Path | None = None,
        notes: Sequence[str] = (),
        review: ReviewSetup | None = None,
        persuasive: bool = False,
        persuasive_notes: Sequence[str] = (),
    ) -> Components:
        """Wire the components over the given Writers and scoring model.

        ``writers`` maps ``primary`` (required) and ``secondary`` to a Writer. ``roles`` maps
        each job of ``JOBS`` to one of them (default: all ``primary``). ``review`` turns review
        on; it runs only when there is a second writer, and otherwise a note says so.

        ``roles`` may also name ``persuasive_writer`` (default ``primary``) and ``reader``
        (default ``secondary`` when there is a second writer, else ``primary``). Unlike the
        other jobs, either of these naming a second writer that is not configured is not an
        error: the primary writer plays it, and ``persuasive_notes`` says that one model plays
        both. ``persuasive`` names the two in the usage table. ``persuasive_notes`` are notes
        already worked out from the settings (``Settings.persuasive_notes``).
        """
        parameters = parameters if parameters is not None else Parameters()
        problems = parameters.problems()
        if problems:
            raise SetupProblem("The parameters are out of range: " + "; ".join(problems) + ".")
        if "primary" not in writers:
            raise SetupProblem("No primary writer is configured. Run `shannon setup`.")
        tracked = {
            slot: writer
            if isinstance(writer, TrackedWriter)
            else TrackedWriter(writer, SLOT_LABELS.get(slot, slot))
            for slot, writer in writers.items()
        }
        chosen = {job: "primary" for job in JOBS}
        chosen.update({job: slot for job, slot in (roles or {}).items() if job in JOBS})
        for job, slot in chosen.items():
            if slot not in tracked:
                raise SetupProblem(
                    f"The {job} is set to the {slot} writer, but no {slot} writer is "
                    "configured. Run `shannon setup`."
                )

        persuasive_slots = {
            "persuasive_writer": "primary",
            "reader": "secondary" if "secondary" in tracked else "primary",
        }
        persuasive_slots.update(
            {job: slot for job, slot in (roles or {}).items() if job in PERSUASIVE_JOBS}
        )
        persuasive_note_list = list(persuasive_notes)
        for job, slot in persuasive_slots.items():
            if slot not in tracked:
                # RL-4 asks for two models; it does not stop a run that has only one.
                if not persuasive_notes:
                    persuasive_note_list.append(
                        ROLE_FALLBACK_NOTE.format(
                            role=job, source="the roles given", player=_PLAYER_NAMES[job]
                        )
                    )
                persuasive_slots[job] = "primary"
        chosen.update(persuasive_slots)
        writing, reading = tracked[chosen["persuasive_writer"]], tracked[chosen["reader"]]
        if not persuasive_note_list and (writing.provider, writing.model) == (
            reading.provider,
            reading.model,
        ):
            persuasive_note_list.append(
                ONE_MODEL_NOTE.format(model=writing.model, provider=writing.provider)
            )

        def writer_for(job: str) -> TrackedWriter:
            return tracked[chosen[job]]

        scoring_writer = None
        inner = getattr(scoring, "writer", None)
        if isinstance(inner, Writer):
            # See the scoring model's failures too, so they can be explained in plain words.
            scoring_writer = (
                inner if isinstance(inner, TrackedWriter) else TrackedWriter(inner, SCORER_LABEL)
            )
            scoring.writer = scoring_writer  # type: ignore[attr-defined]

        segmenter = MarkdownSegmenter()
        measurer = ModelMeasurer.from_scoring_model(scoring, parameters)
        planner_options: dict[str, Any] = {
            "prompts_dir": prompts_dir,
            "max_tokens": PLANNER_MAX_TOKENS,
        }
        planner: Any = ModelPlanner(writer_for("planner"), parameters, **planner_options)
        run_planner: Any = ModelPlanner(
            writer_for("planner"), dataclasses.replace(parameters, r_max=0), **planner_options
        )
        drafter: Any = ModelDrafter(writer_for("drafter"), parameters, prompts_dir=prompts_dir)
        finalizer: Any = Finalizer(
            ModelStitcher(writer_for("stitcher"), parameters, prompts_dir=prompts_dir),
            ModelHumanizer(writer_for("humanizer"), parameters, prompts_dir=prompts_dir),
            segmenter,
            measurer,
            parameters,
        )
        all_notes = list(notes)
        review_log = None
        if review is not None and "secondary" not in tracked:
            all_notes.append(NO_REVIEWER_NOTE)
        elif review is not None:
            slot = review.slot if review.slot in tracked else "secondary"
            chosen["reviewer"] = slot
            reviewer = ModelReviewer(
                tracked[slot],
                parameters,
                prompts_dir=prompts_dir,
                max_tokens=REVIEWER_MAX_TOKENS,
            )
            stages = tuple(stage for stage in STAGES if stage in review.stages)
            rounds = max(1, review.rounds)
            review_log = ReviewLog(reviewer=reviewer.name, stages=stages, rounds=rounds)
            same = [job for job in ("planner", "drafter") if chosen[job] == slot]
            if same:
                all_notes.append(
                    f"The reviewer is the {SLOT_LABELS.get(slot, slot)}, which is also the "
                    f"{' and '.join(same)}, so it reviews its own work. Review is worth more "
                    "from the other writer (roles.reviewer)."
                )
            if "outline" in stages:
                planner = ReviewingPlanner(planner, reviewer, review_log, rounds)
                run_planner = ReviewingPlanner(run_planner, reviewer, review_log, rounds)
            if "draft" in stages:
                drafter = ReviewingDrafter(drafter, reviewer, review_log, segmenter, rounds)
            if "final" in stages:
                finalizer = ReviewingFinalizer(finalizer, reviewer, review_log)
        return cls(
            parameters=parameters,
            writers=tracked,
            roles=chosen,
            persuasive_writer=tracked[chosen["persuasive_writer"]],
            reader=tracked[chosen["reader"]],
            scoring=scoring,
            planner=planner,
            run_planner=run_planner,
            drafter=drafter,
            measurer=measurer,
            segmenter=segmenter,
            finalizer=finalizer,
            notes=tuple(all_notes),
            scoring_writer=scoring_writer,
            review_log=review_log,
            review_requested=review is not None,
            persuasive=persuasive,
            persuasive_notes=tuple(persuasive_note_list),
        )

    # ------------------------------------------------------------------ running

    def controller(self, *, final_draft: bool = True, repeat: bool = False) -> Controller:
        """A Controller over these components.

        With ``final_draft=False`` the final draft is put off (:class:`DeferredFinal`) and the
        Measurer and Drafter remember their answers. ``repeat=True`` uses those remembered
        answers, so a run with the real Finalizer repeats the edit loop exactly, at no cost.
        """
        measurer: Any = self.measurer
        drafter: Any = self.drafter
        if not final_draft:
            self._memo = (MemoMeasurer(self.measurer), MemoDrafter(self.drafter))
        if (not final_draft or repeat) and self._memo is not None:
            measurer, drafter = self._memo
        return Controller(
            planner=self.run_planner,
            drafter=drafter,
            measurer=measurer,
            finalizer=self.finalizer if final_draft else DeferredFinal(self.segmenter),
            segmenter=self.segmenter,
            parameters=self.parameters,
            outline_check=check_outline,
            scoring_retries=0,  # ModelMeasurer already retries each request (ADR 0012)
            usage=self.usage_counts,
        )

    def stream_to(self, on_text: Callable[[str], None] | None) -> None:
        """Send the Drafter's text, piece by piece as it is written, to ``on_text``."""
        self.drafter.on_text = on_text

    def review_to(self, listener: Listener | None) -> None:
        """Tell ``listener`` about each review as it happens (see ``modes.review.Listener``)."""
        if self.review_log is not None:
            self.review_log.listener = listener

    def forget_reviews(self, *stages: str) -> None:
        """Drop the reviews of ``stages``, before that stage of the piece is done again."""
        if self.review_log is not None:
            self.review_log.forget(*stages)

    def save_review(self, record_dir: str | Path) -> Path | None:
        """Write what the reviewer said beside the run's record, as ``review/``. Returns the
        folder, or None when there was no review."""
        if self.review_log is None:
            return None
        return self.review_log.save(record_dir)

    # ------------------------------------------------------------------ what was used

    def usage(self) -> list[ModelUsage]:
        """One entry per model: the writing models in slot order, then the scoring model."""
        found = []
        for slot, writer in self.writers.items():
            named = (*JOBS, "reviewer", *(PERSUASIVE_JOBS if self.persuasive else ()))
            jobs = tuple(job for job in named if self.roles.get(job) == slot)
            found.append(
                ModelUsage(
                    SLOT_LABELS.get(slot, slot),
                    writer.provider,
                    writer.model,
                    jobs,
                    writer.requests,
                    writer.input_tokens,
                    writer.output_tokens,
                )
            )
        used = self.scoring.usage()
        found.append(
            ModelUsage(
                SCORER_LABEL,
                self.scoring.provider,
                self.scoring.model,
                ("scoring",),
                used.requests,
                used.input_tokens,
                used.output_tokens,
                used.cache_hits,
            )
        )
        return found

    def usage_counts(self) -> dict[str, int]:
        """The same numbers as whole numbers by name, for ``Report.counts``."""
        counts: dict[str, int] = {}
        for entry in self.usage():
            counts[f"{entry.key}_requests"] = entry.requests
            counts[f"{entry.key}_input_tokens"] = entry.input_tokens
            counts[f"{entry.key}_output_tokens"] = entry.output_tokens
            if entry.label == SCORER_LABEL:
                counts[f"{entry.key}_cache_hits"] = entry.cache_hits
        return counts

    def persuasive_players(self) -> dict[str, tuple[str, str]]:
        """Which provider and model plays each role of a persuasive run, for its record (RL-4):
        ``{"writer": (provider, model), "reader": (provider, model)}``."""
        return {
            "writer": (self.persuasive_writer.provider, self.persuasive_writer.model),
            "reader": (self.reader.provider, self.reader.model),
        }

    def problems(self) -> list[str]:
        """One plain sentence per kind of failure a model had, with what to do next."""
        found: list[str] = []
        tracked = list(self.writers.values())
        if self.scoring_writer is not None:
            tracked.append(self.scoring_writer)
        for writer in tracked:
            for error in writer.failures.values():
                line = explain_failure(error, writer.label, writer.model)
                if line not in found:
                    found.append(line)
        return found

    def forget_problems(self) -> None:
        """Clear the remembered failures, before a step whose own failures are to be shown."""
        for writer in [*self.writers.values(), self.scoring_writer]:
            if writer is not None:
                writer.failures.clear()

    def close(self) -> None:
        """Release the network clients. Safe to call more than once."""
        for writer in self.writers.values():
            writer.close()
        self.scoring.close()


def build_components(
    settings: Settings,
    cache_path: str | Path | None,
    *,
    prompts_dir: str | Path | None = None,
    persuasive: bool = False,
) -> Components:
    """Build the components of a run from the settings.

    The writing models come from ``writers`` and ``roles``, the scoring model from ``scorer``
    (through ``build_scoring_model``, with its answer cache at ``cache_path``), and the tuning
    values from ``parameters``. Raises :class:`SetupProblem`, worded for a person, when a key is
    missing or a value is unusable. ``persuasive=True`` is for a persuasive run: the usage table
    then names the Writer and the Reader.
    """
    parameters = Parameters.from_dict(dataclasses.asdict(settings.parameters))
    tries = parameters.t_max + 1
    writers: dict[str, Writer] = {}
    slots = [("primary", settings.writers.primary), ("secondary", settings.writers.secondary)]
    try:
        for slot, model in slots:
            if model is None:
                continue
            lookup = settings.key_for(model)
            if not lookup.found or not lookup.value:
                raise SetupProblem(
                    f"No API key was found for the {SLOT_LABELS[slot]} ({model.provider}). Set "
                    f"the environment variable {model.key_env}, or run `shannon setup`."
                )
            writers[slot] = build_writer(
                model.provider, model.model, lookup.value, max_attempts=tries
            )
        try:
            scoring = build_scoring_model(settings, cache_path, max_tokens=SCORING_MAX_TOKENS)
        except AuthenticationError:
            scorer = settings.scorer
            raise SetupProblem(
                f"No API key was found for the scoring model ({scorer.provider}). Set the "
                f"environment variable {scorer.key_env}, or run `shannon setup`."
            ) from None
    except BaseException:
        for writer in writers.values():
            writer.close()
        raise

    review = None
    if settings.review.enabled:
        review = ReviewSetup(
            stages=tuple(settings.review.stages),
            rounds=settings.review.rounds,
            slot=settings.roles.reviewer,
        )
    roles = {job: getattr(settings.roles, job) for job in (*JOBS, *PERSUASIVE_JOBS)}
    return Components.assemble(
        writers,
        scoring,
        parameters,
        roles=roles,
        prompts_dir=prompts_dir,
        review=review,
        persuasive=persuasive,
        persuasive_notes=settings.persuasive_notes,
    )
