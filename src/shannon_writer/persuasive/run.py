"""A persuasive run from start to result, and the writing type ``persuasive`` (specification,
Algorithm 1, Figure 2, PJ-1 to PJ-8, WT-1 to WT-5, RC-1 to RC-6, Proposition 3, Section 8).

``run_persuasive(root, settings)`` takes a project folder and, with nobody present, produces an
article, a report and the record of every turn. It joins the pieces of the flow in this order:

1. Load the project once (``load_project``): that snapshot is what the run uses, whatever
   happens to the files afterwards (PJ-6). An identifier given for the run that is not in the
   project is an error before the run starts.
2. Work out the limits: a value given when the run is started wins over the project's, which
   wins over the settings (PJ-5, ``PersuasiveParameters.resolve``).
3. Create the run folder under ``.shannon/runs/``, build the models, open ``record.jsonl`` and
   write the ``run_start`` entry: the type, the whole snapshot, the limits, which model plays
   each role, whether the run is attended, the choices fixed for it and the seed of its draws.
4. Check that the project is complete for the type (PJ-3). If not, the run ends Rejected and
   names the file and the item, before any request to a model.
5. Setup and negotiation (``setup_and_negotiate``). No agreement, or a fault, ends the run
   Rejected; the exchange is in the record.
6. The writing loop (``write_draft``), then the ending (``run_ending``).
7. The hand-over, the edit loop and the final draft (``hand_over``).
8. The Reader's verdict on the final text (``final_verdict``).
9. The ``run_end`` entry with the outcome; then ``final.md``, ``report.md`` and
   ``articles/<run folder>.md`` at the top of the project, and ``persuasive-report.json`` in
   the run folder.

**The outcome** (Section 8) is worked out by ``combine_outcome``; ``docs/harness.md`` has the
table. Rejected when no article was produced (an incomplete project, no agreement, a fault or a
stop before any body segment was written); otherwise the edit loop's outcome, made Partial when
a fault, a *stop* or a cancel cut the drafting short. After a *stop*, or a cancel, the draft is
delivered as it stands and no further stage runs.

A run never writes to the corpus files (PJ-7): everything it writes is in the run folder,
``final.md``, ``report.md`` and ``articles/``.

**The writing type.** ``WRITING_TYPE`` registers the flow as ``persuasive``. Its options for
``shannon run`` are ``--persona``, ``--benefit``, ``--truth``, ``--length`` and ``--attended``.
A run is unattended unless ``--attended`` is given, and then the only question it asks is the
one at the pause (PJ-4, WL-10); how that question is asked is passed in (``ask_pause``).
"""

from __future__ import annotations

import json
import random
import shutil
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from shannon_writer.core.controller import Progress, ProgressKind
from shannon_writer.core.record import Outcome
from shannon_writer.persuasive.ending import (
    EndingEnd,
    EndingResult,
    FinalVerdict,
    final_verdict,
    run_ending,
)
from shannon_writer.persuasive.estimate import estimate, estimate_lines
from shannon_writer.persuasive.handover import HandoverResult, hand_over
from shannon_writer.persuasive.loop import LoopEnd, LoopResult, write_draft
from shannon_writer.persuasive.messages import (
    CONCLUSION,
    TITLE,
    PauseChoice,
    ReaderRequestKind,
)
from shannon_writer.persuasive.negotiation import (
    FAULT,
    STOPPED,
    NegotiationResult,
    fixed_choices,
    setup_and_negotiate,
)
from shannon_writer.persuasive.parameters import PersuasiveParameters
from shannon_writer.persuasive.reader import Reader
from shannon_writer.persuasive.record import (
    RECORD_FILE,
    Actor,
    EntryKind,
    RecordWriter,
    read_record,
)
from shannon_writer.persuasive.report import (
    REPORT_JSON,
    ReportFacts,
    build_report,
    render_report,
)
from shannon_writer.persuasive.stages import stage_of
from shannon_writer.persuasive.state import RunState, render_article
from shannon_writer.persuasive.writer_role import WriterRole
from shannon_writer.projects import check_complete, load_project
from shannon_writer.projects.model import Defaults, ProjectContent
from shannon_writer.tui.project import Project
from shannon_writer.writing_types.base import OptionAdder, RunContext, WritingType

if TYPE_CHECKING:
    from shannon_writer.config.settings import Settings
    from shannon_writer.runner.assemble import Components

__all__ = [
    "ARTICLES_DIR",
    "INCOMPLETE_PROJECT",
    "NAME",
    "WRITING_TYPE",
    "PersuasiveRun",
    "RunOptions",
    "combine_outcome",
    "parse_pause_answer",
    "run_persuasive",
]

NAME = "persuasive"
ARTICLES_DIR = "articles"
"""Where each run keeps its own copy of the article, ``articles/<run folder name>.md``."""
CACHE_FILE = "scoring-cache.jsonl"
INCOMPLETE_PROJECT = "incomplete project"
"""The reason of a run on a project that is not complete for the type (PJ-3)."""
NO_RUN_EXIT_CODE = 2

PAUSE_QUESTION = (
    "The Reader has asked {x} questions the Writer accepted. Continue, wrap up or stop? "
    "(continue / wrap up / stop)"
)
HARNESS_PAUSE_QUESTION = (
    "{x} reader questions have been accepted so far. Continue, wrap up or stop?"
)
"""What the harness asks at the pause, through the session's own way of asking a question."""
PAUSE_ANSWERS = "Please answer continue, wrap up or stop."
NO_PAUSE_ANSWER = "No answer was given, so the run wraps up."
BRIEF_IGNORED = (
    "--brief and --yes do not apply to --type persuasive: it writes from the project's truths, "
    "benefits and personas, and asks nothing unless --attended is given."
)


# ====================================================================== what a run is given


@dataclass(frozen=True)
class RunOptions:
    """The values given when the run was started (``shannon run``'s options for this type).
    ``None`` leaves a choice to the project's default, else to the Writer or the draw."""

    persona: str | None = None
    benefit: str | None = None
    truth: str | None = None
    """The starting truth of the first attempt."""
    length: int | None = None
    """The requested length, in body segments."""


@dataclass(frozen=True)
class PersuasiveRun:
    """How a persuasive run ended.

    ``outcome`` is ``None`` when no run was made (a problem before the run folder existed:
    settings, an option, a missing key); ``problem`` then says why. Otherwise the run folder
    holds the record, and ``reason`` is the ``run_end`` entry's reason.
    """

    outcome: Outcome | None
    reason: str | None = None
    problem: str | None = None
    run_folder: Path | None = None
    record_path: Path | None = None
    final_path: Path | None = None
    article_path: Path | None = None
    report_path: Path | None = None
    report: dict[str, Any] = field(default_factory=dict)
    notes: tuple[str, ...] = ()

    @property
    def exit_code(self) -> int:
        """0 for Converged or Bounded, 1 for Partial, 2 for Rejected or no run."""
        from shannon_writer.runner.report import exit_code

        return NO_RUN_EXIT_CODE if self.outcome is None else exit_code(self.outcome)


class _NoRun(Exception):
    """A problem found before the run began. The message is a sentence for the person."""


def _never() -> bool:
    return False


def _quiet(line: str) -> None:
    return None


# ====================================================================== the outcome


def combine_outcome(
    *,
    agreed: bool,
    body_written: bool,
    delivered_as_it_stands: bool = False,
    edit_loop: Outcome | None = None,
    drafting_cut_short: bool = False,
) -> Outcome:
    """The outcome of a persuasive run (Section 8), from how its pieces ended.

    - No agreement, or no body segment written: Rejected (no article).
    - The draft delivered as it stands after a *stop* or a cancel: Partial.
    - Otherwise the edit loop's outcome; Converged or Bounded becomes Partial when a fault cut
      the drafting short. A Rejected edit loop delivered nothing, so the run is Rejected.
    """
    if not agreed or not body_written:
        return Outcome.REJECTED
    if delivered_as_it_stands:
        return Outcome.PARTIAL
    if edit_loop is None:
        return Outcome.REJECTED
    if drafting_cut_short and edit_loop in (Outcome.CONVERGED, Outcome.BOUNDED):
        return Outcome.PARTIAL
    return edit_loop


# ====================================================================== the run


def run_persuasive(
    root: str | Path,
    settings: Settings,
    *,
    options: RunOptions | None = None,
    make_components: Callable[[Settings, Path], Components] | None = None,
    ask_pause: Callable[[int], PauseChoice | str | None] | None = None,
    should_cancel: Callable[[], bool] | None = None,
    say: Callable[[str], None] = _quiet,
    seed: int | None = None,
    on_stage: Callable[[str], None] | None = None,
) -> PersuasiveRun:
    """Run the persuasive flow on the project in ``root``. See the module docstring.

    ``settings`` are the loaded settings (``config.settings.load_settings``).
    ``make_components(settings, cache_path)`` builds the models; the default is
    ``runner.assemble.build_components`` with ``persuasive=True``. ``ask_pause(x)`` makes the
    run attended: it is asked at each pause and returns ``continue``, ``wrap up`` or ``stop``,
    or ``None`` for no answer; leave it out for an unattended run. ``should_cancel`` is asked
    between steps. ``say`` gets one line of progress per step. ``seed`` seeds every random draw
    of the run and is recorded in ``run_start``; by default one is drawn. ``on_stage`` gets the
    name of the run's stage (a state of Figure 2: ``stages.STAGES``) each time it changes; it is
    worked out from the same record entries the progress lines come from.
    """
    options = options or RunOptions()
    cancelled = should_cancel or _never
    paths = Project.at(root)
    try:
        content = load_project(paths.root)  # the snapshot the run uses (PJ-6)
        _check_options(content, options)
        parameters = _parameters(content, options, settings)
    except (_NoRun, NotADirectoryError) as problem:
        say(str(problem))
        return PersuasiveRun(None, problem=str(problem))
    fixed = fixed_choices(
        content,
        benefit=options.benefit,
        persona=options.persona,
        starting_truth=options.truth,
        length=options.length,
    )
    seed = random.SystemRandom().randrange(2**32) if seed is None else seed

    run_folder = paths.new_run_dir()
    try:
        components = _components(settings, run_folder, make_components)
    except _NoRun as problem:
        shutil.rmtree(run_folder, ignore_errors=True)
        say(str(problem))
        return PersuasiveRun(None, problem=str(problem))
    try:
        for note in components.persuasive_notes:
            say(note)
        record = _WatchedRecord(run_folder / RECORD_FILE, say, on_stage)
        try:
            return _Run(
                paths,
                content,
                parameters,
                fixed,
                seed,
                components,
                record,
                ask_pause,
                cancelled,
                say,
            ).run()
        finally:
            record.close()
    finally:
        components.close()


def incomplete_lines(content: ProjectContent, problems: list[str]) -> list[str]:
    """What a run says about a project that is not complete for the type (PJ-3): the project, then
    one line for each problem, naming the file and the item. ``--estimate`` says it the same
    way."""
    return [
        f"The project at {content.root} is not complete for --type {NAME}:",
        *(f"  {line}" for line in problems),
    ]


def _check_options(content: ProjectContent, options: RunOptions) -> None:
    """An identifier given for the run must name an item of the project."""
    for flag, value, found, items in (
        ("--persona", options.persona, content.persona, content.personas),
        ("--benefit", options.benefit, content.benefit, content.benefits),
        ("--truth", options.truth, content.truth, content.truths),
    ):
        if value is not None and found(value) is None:
            known = ", ".join(item.id for item in items) or "none"
            raise _NoRun(
                f"{flag} {value} is not in the project at {content.root}. Its identifiers are: "
                f"{known}. Nothing was run."
            )
    if options.length is not None and options.length < 1:
        raise _NoRun(f"--length must be 1 or more, not {options.length}. Nothing was run.")


def _parameters(
    content: ProjectContent, options: RunOptions, settings: Settings
) -> PersuasiveParameters:
    """The limits of the run (PJ-5): the run's --length, then the project's (its default length,
    then its ``[persuasive]`` table), then the settings."""
    run_values = {} if options.length is None else {"length": options.length}
    project_values = dict(content.persuasive)
    if content.defaults.length is not None:
        project_values["length"] = content.defaults.length
    try:
        return PersuasiveParameters.resolve(
            run_values, project_values, getattr(settings, "persuasive", None)
        )
    except ValueError as problem:
        raise _NoRun(
            f"The limits of the run are not usable: {problem}. Check the [persuasive] table of "
            "project.toml and the persuasive settings (`shannon config show`). Nothing was run."
        ) from None


def _components(
    settings: Settings, run_folder: Path, make: Callable[[Settings, Path], Components] | None
) -> Components:
    from shannon_writer.runner import assemble
    from shannon_writer.runner.assemble import SetupProblem

    try:
        if make is None:
            components = assemble.build_components(
                settings, run_folder / CACHE_FILE, persuasive=True
            )
        else:
            components = make(settings, run_folder / CACHE_FILE)
    except SetupProblem as problem:
        raise _NoRun(str(problem)) from None
    components.persuasive = True  # the usage table names the Writer and the Reader
    return components


class _Run:
    """One run, once its folder, its models and its record exist."""

    def __init__(
        self,
        paths: Project,
        content: ProjectContent,
        parameters: PersuasiveParameters,
        fixed: Defaults,
        seed: int,
        components: Components,
        record: _WatchedRecord,
        ask_pause: Callable[[int], PauseChoice | str | None] | None,
        should_cancel: Callable[[], bool],
        say: Callable[[str], None],
    ) -> None:
        self.paths = paths
        self.content = content
        self.parameters = parameters
        self.fixed = fixed
        self.seed = seed
        self.components = components
        self.record = record
        self.ask_pause = ask_pause
        self.should_cancel = should_cancel
        self.say = say
        self.run_folder = record.path.parent
        players = components.persuasive_players()
        self.models = {
            role: {"provider": provider, "model": model}
            for role, (provider, model) in players.items()
        }
        self.notes: list[str] = list(components.persuasive_notes)
        self.state: RunState | None = None
        self.loop: LoopResult | None = None
        self.ending: EndingResult | None = None
        self.handed: HandoverResult | None = None
        self.final: FinalVerdict | None = None
        self.problems: tuple[str, ...] = ()
        record.state_of = lambda: self.state

    # ------------------------------------------------------------------ the steps

    def run(self) -> PersuasiveRun:
        self.record.append(EntryKind.RUN_START, Actor.CONTROLLER, self._run_start())
        problems = check_complete(self.content, NAME, self.parameters.min_truths)
        if problems:  # PJ-3: before any request to a model
            self.problems = tuple(problems)
            for line in incomplete_lines(self.content, problems):
                self.say(line)
            return self._end(Outcome.REJECTED, INCOMPLETE_PROJECT)

        state = self.state = RunState(self.content, self.parameters)
        retries = self.components.parameters.t_max
        writer = WriterRole(self.components.persuasive_writer, self.record, retries)
        readers: list[Reader] = []

        def make_reader(soul_document: str) -> Reader:
            reader = Reader(self.components.reader, soul_document, self.record, retries)
            readers.append(reader)
            return reader

        self.say(f"Project: {self.content.name} (version {self.content.version}).")
        negotiated = setup_and_negotiate(
            state,
            make_reader,
            writer,
            self.record,
            rng=random.Random(self.seed),
            fixed=self.fixed,
            should_cancel=self.should_cancel,
        )
        self.notes += negotiated.notes
        if not negotiated.agreed:
            return self._not_agreed(negotiated)
        reader = readers[-1]

        loop = self.loop = write_draft(
            state,
            reader,
            writer,
            self.record,
            ask_pause=self.ask_pause,
            should_cancel=self.should_cancel,
            agreement_seq=negotiated.agreement_seq,
        )
        self.notes += _loop_notes(loop)
        if loop.end in (LoopEnd.STOPPED, LoopEnd.CANCELLED):
            return self._as_it_stands(
                "The person chose stop at the pause."
                if loop.end is LoopEnd.STOPPED
                else "The run was stopped by request during the writing loop."
            )
        if not state.body:  # the Writer failed before a body segment was written
            return self._end(Outcome.REJECTED, FAULT)
        if loop.finished:
            ending = self.ending = run_ending(
                state, reader, writer, self.record, should_cancel=self.should_cancel
            )
            self.notes += _ending_notes(ending)
            if ending.cancelled:
                return self._as_it_stands("The run was stopped by request during the ending.")

        self.say("Handing the draft over to the edit loop.")
        handed = self.handed = hand_over(
            state,
            writer,
            self.record,
            self.components,
            self.run_folder,
            progress=self._edit_progress,
            should_cancel=self.should_cancel,
        )
        self.notes += handed.notes
        if handed.cancelled:
            self.notes.append("The run was stopped by request during the edit loop.")
        elif handed.text is not None:
            self.final = final_verdict(state, reader, handed.text)
            if self.final.missing:
                self.notes.append(
                    "The Reader failed to give its verdict on the final text, so it is missing."
                )
        cut_short = loop.cut_short or (self.ending is not None and self.ending.cut_short)
        outcome = combine_outcome(
            agreed=True,
            body_written=True,
            edit_loop=handed.outcome,
            drafting_cut_short=cut_short,
        )
        if handed.cancelled:
            reason: str | None = STOPPED
        elif outcome in (Outcome.PARTIAL, Outcome.REJECTED):
            reason = FAULT
        else:
            reason = None
        return self._end(outcome, reason, text=handed.text)

    def _not_agreed(self, negotiated: NegotiationResult) -> PersuasiveRun:
        reason = negotiated.reason or FAULT
        if reason == STOPPED:
            self.notes.append("The run was stopped by request before an agreement was reached.")
        return self._end(Outcome.REJECTED, reason)

    def _as_it_stands(self, why: str) -> PersuasiveRun:
        """A *stop* at the pause, or a cancel: deliver the draft as it stands, and run no further
        stage (WL-11). With no body segment there is nothing to deliver: Rejected."""
        state = self.state
        assert state is not None
        self.notes.append(why)
        if not state.body:
            return self._end(Outcome.REJECTED, STOPPED)
        self.notes.append(
            "The draft was delivered as it stood; it did not go through the edit loop."
        )
        return self._end(Outcome.PARTIAL, STOPPED, text=render_article(state))

    # ------------------------------------------------------------------ the end

    def _end(self, outcome: Outcome, reason: str | None, text: str | None = None) -> PersuasiveRun:
        """Write the ``run_end`` entry, then the article, its copy and the report."""
        final_path = article_path = None
        if text is not None:
            final_path = self.paths.final_path
            article_path = self.paths.root / ARTICLES_DIR / f"{self.run_folder.name}.md"
        data = build_report(self._facts(outcome, reason, text, final_path, article_path))
        headline = data["headline"]
        notes = [*headline, *(note for note in data["notes"] if note not in headline)]
        data["notes"] = notes[len(headline) :]
        self.record.append(
            EntryKind.RUN_END,
            Actor.CONTROLLER,
            {"outcome": outcome.value, "reason": reason, "notes": notes},
        )

        if text is not None:
            assert final_path is not None and article_path is not None
            body = text if text.endswith("\n") else text + "\n"
            final_path.write_text(body, encoding="utf-8")
            article_path.parent.mkdir(parents=True, exist_ok=True)
            article_path.write_text(body, encoding="utf-8")
        report_path = self.paths.report_path
        report_path.write_text(render_report(data, self._base_report(final_path)), encoding="utf-8")
        (self.run_folder / REPORT_JSON).write_text(
            json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )

        self._say_end(outcome, text, final_path, article_path, report_path, data)
        return PersuasiveRun(
            outcome,
            reason,
            run_folder=self.run_folder,
            record_path=self.record.path,
            final_path=final_path,
            article_path=article_path,
            report_path=report_path,
            report=data,
            notes=tuple(notes),
        )

    def _facts(
        self,
        outcome: Outcome,
        reason: str | None,
        text: str | None,
        final_path: Path | None,
        article_path: Path | None,
    ) -> ReportFacts:
        return ReportFacts(
            outcome=outcome,
            reason=reason,
            content=self.content,
            parameters=self.parameters,
            fixed=self.fixed,
            seed=self.seed,
            models=self.models,
            attended=self.ask_pause is not None,
            run_folder=self.run_folder,
            record_path=self.record.path,
            notes=tuple(dict.fromkeys(self.notes)),
            state=self.state,
            entries=read_record(self.record.path).entries,
            loop=self.loop,
            ending=self.ending,
            final=self.final,
            handed=self.handed,
            text=text,
            final_path=final_path,
            article_path=article_path,
            problems=self.problems,
        )

    def _base_report(self, final_path: Path | None) -> str | None:
        """The edit loop's own report (FD-5), when the draft went through it."""
        if self.handed is None:
            return None
        from shannon_writer.runner.report import render_report as render_base

        components = self.components
        return render_base(
            self.handed.run,
            components.usage(),
            parameters=components.parameters,
            final_path=final_path,
            review=components.review_log,
            review_requested=components.review_requested,
        )

    def _say_end(
        self,
        outcome: Outcome,
        text: str | None,
        final_path: Path | None,
        article_path: Path | None,
        report_path: Path,
        data: Mapping[str, Any],
    ) -> None:
        from shannon_writer.runner.report import outcome_line

        if text is not None:
            self.say(
                f"Saved the article to {final_path} ({len(text.split()):,} words), a copy to "
                f"{article_path}, and the report to {report_path}."
            )
        else:
            self.say(f"No article was written. The report is in {report_path}.")
        self.say(outcome_line(outcome))
        for line in data["headline"]:
            self.say(f"  {line}")
        for note in data["notes"]:
            self.say(f"  {note}")
        self.say(f"The record of every turn is {self.record.path}.")

    # ------------------------------------------------------------------ pieces

    def _run_start(self) -> dict[str, Any]:
        return {
            "type": NAME,
            "project": self.content.to_dict(),
            "parameters": self.parameters.to_dict(),
            "models": self.models,
            "attended": self.ask_pause is not None,
            "fixed": self.fixed.to_dict(),
            "seed": self.seed,
        }

    def _edit_progress(self, event: Progress) -> None:
        if event.kind in (ProgressKind.PASS, ProgressKind.NOTE) and event.message:
            self.say(event.message)


def _loop_notes(loop: LoopResult) -> list[str]:
    notes = []
    for fault in loop.faults:
        notes.append(f"The writing loop was cut short: {fault}")
    if loop.unruled is not None:
        notes.append(
            f"Question {loop.unruled} was left unruled, because the Writer failed to rule."
        )
    return notes


def _ending_notes(ending: EndingResult) -> list[str]:
    if ending.end is EndingEnd.CUT_SHORT:
        return [f"The ending was cut short: {ending.fault}"]
    if ending.end is EndingEnd.VERDICT_MISSING:
        return [
            f"The Reader failed to give its verdict on the draft, so it is missing: {ending.fault}"
        ]
    return []


# ====================================================================== progress, from the record


class _WatchedRecord(RecordWriter):
    """The run's record, which also says one line of progress for the entries a person wants
    to follow: each attempt and round of the negotiation, each question with its ruling, each
    segment written, the pause, the verdicts. It says nothing of the project's text or the
    article."""

    def __init__(
        self,
        path: Path,
        say: Callable[[str], None],
        on_stage: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__(path)
        self._say = say
        self._on_stage = on_stage
        self._stage: str | None = None
        self._final_verdict_asked = False
        self.state_of: Callable[[], RunState | None] = lambda: None
        """Where the run's state is (set by the run once it exists), for the stage."""
        self._requests: dict[int, str] = {}
        self._start = 0
        self._rounds = {"thesis": 0, "truths": 0}
        self._question: tuple[str, str] | None = None
        self._questions = 0
        self._accepted = 0
        self._segments = 0
        self._handed_over = False

    def append(self, kind: Any, actor: Any, data: Any, refs: Any = ()) -> int:
        seq = super().append(kind, actor, data, refs)
        entry: EntryKind | None = None
        content: Mapping[str, Any] = {}
        try:
            entry = EntryKind(kind)
            content = data.to_dict() if hasattr(data, "to_dict") else dict(data)
            line = self._line(seq, entry, content, tuple(refs))
        except Exception:  # progress must never break the run
            line = None
        if line:
            self._say(line)
        self._stage_after(entry, content)
        return seq

    def _stage_after(self, kind: EntryKind | None, data: Mapping[str, Any]) -> None:
        """Tell ``on_stage`` the run's stage if this entry changed it. The stage is the run's
        state, read now that the entry is written."""
        if self._on_stage is None:
            return
        try:
            if (
                kind is EntryKind.READER_REQUEST
                and data.get("kind") == ReaderRequestKind.VERDICT.value
                and self._handed_over
            ):
                self._final_verdict_asked = True
            state = self.state_of()
            stage = stage_of(
                None if state is None else state.phase,
                final_verdict_asked=self._final_verdict_asked,
            )
            if stage != self._stage:
                self._stage = stage
                self._on_stage(stage)
        except Exception:  # progress must never break the run
            return

    def _line(self, seq: int, kind: EntryKind, data: Mapping[str, Any], refs: tuple[int, ...]):
        if kind is EntryKind.SELECTION:
            return (
                f"Setup: the reader is persona {data['persona']}, and the benefit is "
                f"{data['benefit']}."
            )
        if kind is EntryKind.DRAW:
            self._start = data["start"]
            self._rounds = {"thesis": 0, "truths": 0}
            how = "fixed for the run" if data.get("fixed") else "drawn at random"
            return (
                f"Negotiation, attempt {self._start}: starting from truth {data['truth']} ({how})."
            )
        if kind is EntryKind.READER_REQUEST:
            asked = str(data.get("kind"))
            self._requests[seq] = asked
            if asked in self._rounds:
                self._rounds[asked] += 1
            return None
        if kind is EntryKind.READER_ANSWER:
            return self._answer(data, refs)
        if kind is EntryKind.AGREEMENT:
            return (
                f"Agreement on attempt {data['start']}: a thesis and "
                f"{len(data['truths'])} truths in proving order."
            )
        if kind is EntryKind.SEGMENT:
            part = data["part"]
            if part == TITLE:
                return "The title is written."
            if part == CONCLUSION:
                return "The conclusion is written."
            self._segments += 1
            return f"Segment {self._segments} written (part {part})."
        if kind is EntryKind.RULING:
            return self._ruling(data)
        if kind is EntryKind.REWRITE:
            return f"Segment of part {data['part']} rewritten ({data['cause']})."
        if kind is EntryKind.GAP:
            return "A gap was recorded: a question no truth in the project answers."
        if kind is EntryKind.PAUSE:
            choice = data.get("choice")
            what = (
                "nobody answered, so the run wraps up"
                if choice is None
                else f"the person chose {str(choice).replace('_', ' ')}"
            )
            return f"Pause at {data['x']} accepted questions: {what}."
        if kind is EntryKind.HANDOVER:
            self._handed_over = True
            return None
        if kind is EntryKind.FAULT:
            return (
                f"The {data['role']} failed at {data['step']} after {data['attempts']} "
                f"attempt{'s' if data['attempts'] != 1 else ''}."
            )
        return None

    def _answer(self, data: Mapping[str, Any], refs: tuple[int, ...]) -> str | None:
        asked = self._requests.get(refs[0]) if refs else None
        if asked == ReaderRequestKind.QUESTION.value:
            question = data.get("question")
            if question is not None:
                self._questions += 1
                self._question = (str(self._questions), str(question))
            else:
                self._question = None
            return None
        verdict = data.get("verdict")
        if asked in ("thesis", "truths"):
            what = "the thesis" if asked == "thesis" else "the truths"
            return (
                f"Attempt {self._start}, round {self._rounds[asked]} on {what}: the Reader said "
                f"{verdict}."
            )
        if asked == ReaderRequestKind.VERDICT.value:
            on = "the final text" if self._handed_over else "the draft"
            return f"The Reader's verdict on {on}: {verdict}."
        return None

    def _ruling(self, data: Mapping[str, Any]) -> str:
        kind = data["kind"]
        if kind == "none":
            return "The Reader had no question."
        if kind == "accept":
            self._accepted += 1
        identifier = data.get("question") or "?"
        text = self._question[1] if self._question is not None else ""
        quoted = f" \u201c{text}\u201d" if text else ""
        return (
            f"Question {identifier}{quoted}: ruled {kind}. {self._questions} asked, "
            f"{self._accepted} accepted so far."
        )


# ====================================================================== the writing type


def parse_pause_answer(text: str) -> PauseChoice | None:
    """A person's answer at the pause, or ``None`` when it is not one of the three."""
    word = " ".join(text.strip().lower().replace("-", " ").replace("_", " ").split())
    return {
        "continue": PauseChoice.CONTINUE,
        "c": PauseChoice.CONTINUE,
        "wrap up": PauseChoice.WRAP_UP,
        "wrap": PauseChoice.WRAP_UP,
        "w": PauseChoice.WRAP_UP,
        "stop": PauseChoice.STOP,
        "s": PauseChoice.STOP,
    }.get(word)


def pause_asker(
    write: Callable[[str], None], read_line: Callable[[], str], tries: int = 3
) -> Callable[[int], PauseChoice | None]:
    """The question at the pause for ``shannon run --attended``: ``write`` shows it and
    ``read_line`` reads the answer. An answer that is not one of the three is asked again, up
    to ``tries`` times; no answer (end of input) is ``None``, and the run wraps up."""

    def ask(x: int) -> PauseChoice | None:
        for _ in range(tries):
            write(PAUSE_QUESTION.format(x=x))
            try:
                answer = read_line()
            except EOFError:
                return None
            choice = parse_pause_answer(answer)
            if choice is not None:
                return choice
            write("Please answer continue, wrap up or stop.")
        return None

    return ask


def session_pause_asker(session: Any, tries: int = 3) -> Callable[[int], PauseChoice | None]:
    """The question at the pause in the harness: asked through the session
    (``Session.ask_and_wait``), which shows it on the screen and takes the next line typed as
    the answer. An answer that is not one of the three is asked again, up to ``tries`` times.
    No answer, or the question cancelled with Ctrl-C, is ``None``, and the run wraps up."""

    def ask(x: int) -> PauseChoice | None:
        for _ in range(tries):
            answer = session.ask_and_wait(HARNESS_PAUSE_QUESTION.format(x=x))
            if answer is None:
                break
            choice = parse_pause_answer(answer)
            if choice is not None:
                return choice
            session.output.write(PAUSE_ANSWERS)
        session.output.write(NO_PAUSE_ANSWER)
        return None

    return ask


def preview_lines(
    content: ProjectContent, fixed: Defaults, parameters: PersuasiveParameters, attended: bool
) -> list[str]:
    """What the harness shows before a run starts: what is fixed for it and what the Writer will
    choose (IN-4), and how the pause will go."""
    lines = [
        f"The project {content.name} has {len(content.truths)} truths, "
        f"{len(content.benefits)} benefits and {len(content.personas)} personas."
    ]
    fixed_for_run = {
        "persona": fixed.persona,
        "benefit": fixed.benefit,
        "starting truth": fixed.starting_truth,
    }
    set_already = [f"{name} {value}" for name, value in fixed_for_run.items() if value]
    set_already.append(f"length {parameters.length} segments")
    lines.append(f"Fixed for this run: {', '.join(set_already)}.")
    open_choices = {
        "persona": "the Writer will choose it and say why",
        "benefit": "the Writer will choose it and say why",
        "starting truth": "it will be drawn at random",
    }
    left = [f"the {name}: {how}" for name, how in open_choices.items() if not fixed_for_run[name]]
    if left:
        lines.append(f"Left open: {'; '.join(left)}.")
    else:
        lines.append("The persona, the benefit and the starting truth are all fixed.")
    if attended:
        lines.append(
            f"You will be asked at every {parameters.pause_every} accepted questions whether to "
            "continue, wrap up or stop. Ctrl-C stops the run and keeps its record."
        )
    else:
        lines.append(
            f"Nobody can be asked at the pause (every {parameters.pause_every} accepted "
            "questions), so the run wraps up there."
        )
    return lines


def add_options(adder: OptionAdder) -> None:
    adder.add_argument(
        "--persona",
        metavar="ID",
        default=None,
        help="the persona the article is written for (default: the project's, else the Writer "
        "chooses and gives its reason)",
    )
    adder.add_argument(
        "--benefit",
        metavar="ID",
        default=None,
        help="the benefit the article promises (default: the project's, else the Writer chooses)",
    )
    adder.add_argument(
        "--truth",
        metavar="ID",
        dest="starting_truth",
        default=None,
        help="the starting truth of the first attempt at an agreement (default: the project's, "
        "else one drawn at random)",
    )
    adder.add_argument(
        "--length",
        metavar="N",
        type=_positive,
        default=None,
        help="the requested length in body segments (default: the project's, else the "
        "persuasive.length setting)",
    )
    adder.add_argument(
        "--attended",
        action="store_true",
        default=False,
        help="ask on standard input at the pause whether to continue, wrap up or stop. Without "
        "it the run asks nothing and wraps up at the pause",
    )
    adder.add_argument(
        "--estimate",
        action="store_true",
        default=False,
        help="print how many requests a run of this project with these options can make (at "
        "most, and expected, to the Reader and to the Writer), name the models that would play "
        "the Writer, the Reader and the scoring model, and exit without making any request. "
        "Reports an incomplete project the way a run does (exit code 2)",
    )


def _positive(text: str) -> int:
    import argparse

    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a whole number") from None
    if value < 1:
        raise argparse.ArgumentTypeError(f"it must be 1 or more, not {value}")
    return value


def run(context: RunContext) -> Outcome | None:
    """``/run`` and ``shannon run`` for this type: the run goes on in the session's long work
    (so Ctrl-C is noticed between steps), and its outcome sets the exit code."""
    from shannon_writer.config.errors import SettingsError

    session = context.session
    out = context.output
    if session.assume_yes or session.project.brief_file is not None:
        out.write(BRIEF_IGNORED)
    try:
        settings = context.settings()
    except SettingsError as problem:
        out.write(f"The settings do not load: {problem} Run `shannon config show`.")
        session.writing.exit_code = NO_RUN_EXIT_CODE
        return None
    given = context.options
    run_options = RunOptions(
        persona=given.get("persona"),
        benefit=given.get("benefit"),
        truth=given.get("starting_truth"),
        length=given.get("length"),
    )
    if given.get("estimate"):
        return _estimate(context, settings, run_options, bool(given.get("attended")))
    ask_pause = None
    if given.get("attended"):  # shannon run --attended: ask on standard input
        read_line = getattr(session, "read_line", None) or input
        ask_pause = pause_asker(out.write, read_line)
    elif _in_the_harness(session):  # a run started from the screen is attended (WL-10)
        ask_pause = session_pause_asker(session)
    if _in_the_harness(session):
        for line in _preview(session, run_options, settings, ask_pause is not None):
            out.write(line)
    for line in _estimate_lines(session.project.root, run_options, settings):
        out.write(line)

    def work() -> Outcome | None:
        try:
            result = run_persuasive(
                session.project.root,
                settings,
                options=run_options,
                make_components=_session_factory(session),
                ask_pause=ask_pause,
                should_cancel=context.cancel.is_set,
                say=out.write,
                on_stage=session.set_stage,
            )
        finally:
            session.set_stage(None)
        if result.outcome is None:
            session.writing.exit_code = NO_RUN_EXIT_CODE
        else:
            session.set_state(_state_after(result.outcome, context.cancel.is_set()))
        return result.outcome

    context.start_work(work)
    return None


def _estimate_lines(root: Path, options: RunOptions, settings: Settings) -> list[str]:
    """The estimate of the requests a run can make, for the start of a run. A project that does
    not load or is not complete, or limits that are not usable, give none: the run says what is
    wrong."""
    try:
        content = load_project(root)
        _check_options(content, options)
        parameters = _parameters(content, options, settings)
    except (_NoRun, NotADirectoryError):
        return []
    if check_complete(content, NAME, parameters.min_truths):
        return []
    return [*estimate_lines(estimate(parameters, len(content.truths)), settings), ""]


def _estimate(context: RunContext, settings: Settings, options: RunOptions, attended: bool) -> None:
    """``--estimate``: print what a run can cost and make no request to any model. The project is
    loaded and checked as a run does, and an incomplete project is said the same way (exit 2)."""
    session, out = context.session, context.output
    session.writing.exit_code = NO_RUN_EXIT_CODE
    try:
        content = load_project(session.project.root)
        _check_options(content, options)
        parameters = _parameters(content, options, settings)
    except (_NoRun, NotADirectoryError) as problem:
        out.write(str(problem))
        return None
    problems = check_complete(content, NAME, parameters.min_truths)
    if problems:
        for line in incomplete_lines(content, problems):
            out.write(line)
        out.write(
            "No estimate was made, and nothing was sent to any model. Fix the project, then "
            "run --estimate again (`shannon project check` lists what is missing)."
        )
        return None
    for line in estimate_lines(estimate(parameters, len(content.truths)), settings):
        out.write(line)
    if attended:
        out.write(
            "--attended: an attended run is not bounded, because you may answer continue at "
            "every pause. The figures above are for an unattended run."
        )
    out.write("--estimate made no request to any model and wrote nothing, so no run was made.")
    session.writing.exit_code = 0
    return None


def _in_the_harness(session: Any) -> bool:
    """Whether the person is at the screen: ``shannon run`` is not interactive, and reads its
    answers from ``read_line``."""
    return bool(session.interactive) and getattr(session, "read_line", None) is None


def _state_after(outcome: Outcome, cancelled: bool) -> Any:
    from shannon_writer.tui.session import RunState as SessionState

    if cancelled:
        return SessionState.READY
    return SessionState.REJECTED if outcome is Outcome.REJECTED else SessionState.DELIVERED


def _preview(session: Any, options: RunOptions, settings: Settings, attended: bool) -> list[str]:
    """The lines shown before a run starts in the harness. A project that does not load, or
    limits that are not usable, give none: the run says what is wrong."""
    try:
        content = load_project(session.project.root)
        fixed = fixed_choices(
            content,
            benefit=options.benefit,
            persona=options.persona,
            starting_truth=options.truth,
            length=options.length,
        )
        parameters = _parameters(content, options, settings)
    except (_NoRun, NotADirectoryError):
        return []
    return preview_lines(content, fixed, parameters, attended)


def _session_factory(session: Any) -> Callable[[Settings, Path], Components] | None:
    """The session's components factory (tests give one), else the default."""
    return getattr(session, "components_factory", None)


def input_lines(project: Project) -> list[str]:
    return [f"Project: {project.root}"]


WRITING_TYPE = WritingType(
    name=NAME,
    description=(
        "A Writer and a simulated Reader agree on a thesis, then the Writer answers the "
        "Reader's questions one segment at a time"
    ),
    requires=(
        "a project: truths.md (at least 3 truths), benefits.md (at least 1 benefit) and "
        "personas/<id>.md (at least 1 persona with a soul document)"
    ),
    run=run,
    add_options=add_options,
    input_lines=input_lines,
)
