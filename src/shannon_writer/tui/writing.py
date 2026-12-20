"""What the harness does with a piece of writing: the interview, the plan, the run, the files.

This is the behaviour behind plain text typed at the prompt and behind ``/new``, ``/brief``,
``/plan``, ``/draft``, ``/edit``, ``/final``, ``/run`` and ``/report``. ``shannon run`` drives
the same code through a Session with a plain Output.

A piece moves through these stages, and each command does one of them:

1. **The brief.** Text typed at the prompt starts the Planner's interview
   (``modes.interview``): seven questions, one at a time, each of which can be answered or
   skipped with Enter, then a chance to paste source material. The brief is saved to
   ``brief.toml``. A ``brief.toml`` already in the folder is used as it is.
2. **The plan** (``/plan``). The Planner completes the brief; the answers it worked out are
   shown and must be accepted. Then it builds the outline, which is shown as a table, and asks
   "Approve this outline? (yes / edit / re-plan)". Nothing is drafted until the answer is yes.
3. **The draft** (``/draft``). The Drafter's text is shown as it is written.
4. **The edit loop** (``/edit``). The Controller measures and reshuffles; one line per pass.
5. **The final draft** (``/final``). ``final.md`` and ``report.md`` are written and the outcome
   is printed with one sentence saying what it means.

``/run`` does everything that is left, stopping only for the approval. Typing a description
does the interview and then the same.

The Controller owns the edit loop and the record, so ``/run`` is one ``Controller.run`` started
from the approved plan. ``/edit`` is a run whose final draft is put off, and ``/final`` runs the
piece again with the Measurer's and Drafter's answers remembered, so the loop repeats itself
exactly and only the final draft is new (ADR 0014).

With review on (ADR 0017) the second writer reviews the outline before it is shown for
approval, so the user approves the revised outline having seen what the reviewer said; then the
first draft, before the edit loop; and, if asked, the final text, for the report. What it said
is saved as ``review/`` in the run's record folder.

Long work goes through ``Session.start_work``, and questions through ``Session.ask``, so
nothing here blocks on input and nothing here prints.
"""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

from shannon_writer.config.errors import SettingsError
from shannon_writer.config.settings import load_settings
from shannon_writer.core.brief import Brief, Origin
from shannon_writer.core.controller import Progress, ProgressKind, RunResult, State
from shannon_writer.core.errors import Fault, HeadingFault, PlanningFault
from shannon_writer.core.outline import Outline, Plan
from shannon_writer.core.record import Outcome
from shannon_writer.modes.interview import BriefInterview, InterviewQuestion
from shannon_writer.modes.planner import describe_derived
from shannon_writer.runner import assemble
from shannon_writer.runner.assemble import DEFERRED_NOTE, Components, SetupProblem
from shannon_writer.runner.report import exit_code, outcome_line, render_report, signal_chart
from shannon_writer.tui.project import fresh_dir
from shannon_writer.tui.session import RunState
from shannon_writer.tui.type_commands import other_type_in_use

if TYPE_CHECKING:
    from shannon_writer.tui.session import Session

CACHE_FILE = "scoring-cache.jsonl"
DRAFT_FILE = "draft.md"
EDIT_LOOP_DIR = "edit-loop"

INTERVIEW_INTRO = (
    "A few questions first. Press Enter to skip one, and the planner will work its answer out."
)
LIST_HINT = "One per line, or on one line separated by semicolons."
SOURCE_QUESTION = (
    "Paste any source material now (notes, facts, quotations), or press Enter to go on."
)
DESCRIPTION_LABEL = "The user's description of the piece they want:"
DERIVED_QUESTION = "Use these answers? (yes / edit)"
APPROVE_QUESTION = "Approve this outline? (yes / edit / re-plan)"
REPLAN_FEEDBACK = (
    "The user looked at the previous outline and asked for a different one: change the "
    "weights, the order of the key points or the length budgets.",
)
NO_BRIEF = (
    "There is no brief yet. Describe what you want written, or put a brief.toml in this folder."
)
NO_OUTLINE = "There is no outline yet. Type /plan first, or /run to do everything."
NO_DRAFT = "There is no draft yet. Type /draft first, or /run to do everything."
NO_EDIT = "There is no edited work yet. Type /edit first, or /run to do everything."
NO_REPORT = "There is no report yet. One is written when a run ends."
STOPPED = "Stopped. Nothing was written."

YES = {"yes", "y", "ok", "approve", "approved"}
EDIT = {"edit", "e"}
REPLAN = {"re-plan", "replan", "re plan", "r"}

_STATE_LABELS = {
    State.DRAFTING: "Drafting",
    State.MEASURING: "Measuring",
    State.RESHUFFLING: "Reshuffling",
    State.FINALIZING: "Writing the final draft",
}


def open_in_editor(path: Path) -> bool:
    """Open ``path`` in the user's editor and wait. Returns whether an editor ran and exited
    cleanly. The editor is ``$VISUAL``, else ``$EDITOR``, else nano, vim or vi."""
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        return False
    command = os.environ.get("VISUAL") or os.environ.get("EDITOR") or ""
    argv = shlex.split(command)
    if not argv:
        argv = next(([name] for name in ("nano", "vim", "vi") if shutil.which(name)), [])
    if not argv:
        return False
    try:
        return subprocess.call([*argv, str(path)]) == 0
    except OSError:
        return False


@dataclass
class Piece:
    """Where one piece of writing has got to."""

    brief: Brief | None = None
    plan: Plan | None = None
    approved: bool = False
    draft: str | None = None
    edited: RunResult | None = None
    """The edit loop has run (``/edit``) and the final draft is still to be written."""
    result: RunResult | None = None
    """The finished run."""
    run_dir: Path | None = None
    confirmed: tuple[str, ...] | None = None
    """The derived answers the user has accepted, as ``describe_derived`` lists them."""
    goal: str = "plan"
    """How far to go once the outline is approved: ``plan`` (stop there) or ``final``."""


class Writing:
    """The piece a Session is working on, and every step that moves it forward."""

    def __init__(self, session: Session) -> None:
        self.session = session
        self.piece = Piece()
        self.interview: BriefInterview | None = None
        self.components: Components | None = None
        self.exit_code: int | None = None
        """For ``shannon run``: 0, 1 or 2 once a run has ended or failed to start."""
        self._brief_text: str | None = None
        self._settings_mark: Any = None
        self._stream: Any = None
        self._spinner: Any = None
        self._quiet = False
        self._deferred = False
        self._drafts = 0

    @property
    def out(self):
        return self.session.output

    @property
    def project(self):
        return self.session.project

    # ================================================================== plain text: the interview

    def describe(self, text: str) -> None:
        """Plain text typed at the prompt: start the interview for a new piece."""
        if other_type_in_use(self.session, "Describing a piece in plain words"):
            return
        if self.piece.brief is not None or self.project.brief_path.exists():
            self.out.write(
                f"This project already has a brief ({self.project.brief_path}). Type /run to "
                "write it, /brief to see it, or /new to start a fresh one."
            )
            return
        self.piece = Piece(run_dir=self.piece.run_dir)
        self.interview = BriefInterview()
        self.interview.add_source_material(f"{DESCRIPTION_LABEL}\n{text.strip()}")
        self.out.write(INTERVIEW_INTRO)
        self._ask_next()

    def _ask_next(self) -> None:
        assert self.interview is not None
        question = self.interview.next_question()
        if question is None:
            self.session.ask(SOURCE_QUESTION, self._on_source)
            return
        self.session.ask(self._question_text(question), self._on_interview_answer)

    @staticmethod
    def _question_text(question: InterviewQuestion) -> str:
        lines = [f"Question {question.number} of 7: {question.display}"]
        if question.key in ("headings", "key_points"):
            lines.append(f"  {LIST_HINT}")
        elif question.hint:
            lines.append(f"  {question.hint}")
        return "\n".join(lines)

    def _on_interview_answer(self, session: Session, text: str) -> None:
        interview = self.interview
        if interview is None or interview.finished:
            return
        question = interview.next_question()
        answer = text.strip()
        if question is not None and question.key in ("headings", "key_points"):
            if "\n" not in answer and ";" in answer:
                answer = "\n".join(part.strip() for part in answer.split(";"))
        interview.answer(answer)  # an empty answer skips the question
        self._ask_next()

    def _on_source(self, session: Session, text: str) -> None:
        assert self.interview is not None
        self.interview.add_source_material(text)
        brief = self.interview.brief
        self.interview = None
        self._save_brief(brief)
        self.out.write(f"Saved the brief to {self.project.brief_path}.")
        self.piece.goal = "final"
        session.start_work(self._plan)

    # ================================================================== the commands

    def new(self) -> None:
        """``/new``: forget the piece in hand and set its brief aside."""
        self.session.question = None
        self.interview = None
        self.close()
        moved = self.project.set_brief_aside()
        self.piece = Piece()
        self._brief_text = None
        self.exit_code = None
        self.session.set_state(RunState.READY)
        kept = f" The brief of the piece before is kept in {moved}." if moved else ""
        self.out.write(f"Started a new piece.{kept} Describe what you want written.")

    def show_brief(self, args: str = "") -> None:
        """``/brief``: show the brief. ``/brief edit`` opens ``brief.toml`` in the editor."""
        if not self._sync_brief():
            return
        if args.strip().lower() == "edit":
            if self.piece.brief is None and not self.project.brief_path.exists():
                self._save_brief(Brief())  # an empty brief to fill in, with its comments
            before = self.piece.brief
            if self._edit_brief() and self.piece.brief != before:
                self.out.write("The brief changed. Type /plan to build its outline, or /run.")
            return
        brief = self.piece.brief
        if brief is None:
            self.out.write(NO_BRIEF)
            return
        self.out.table(["Answer", "Value", "From"], _brief_rows(brief), title="Brief")
        self.out.write(
            f"The brief is in {self.project.brief_path}. /brief edit opens it in your editor."
        )

    def plan(self) -> None:
        """``/plan``: build the outline from the brief and ask for approval."""
        if not self._have_brief():
            return
        self._start_over()
        self.piece.goal = "plan"
        self.session.start_work(self._plan)

    def draft(self) -> None:
        """``/draft``: write the draft from the approved outline."""
        if not self._sync_brief() or not self._have_outline():
            return
        self.piece.draft = self.piece.edited = self.piece.result = None
        self.session.start_work(self._draft)

    def edit(self) -> None:
        """``/edit``: measure and reshuffle the draft until the loop stops."""
        if not self._sync_brief() or not self._have_outline():
            return
        if self.piece.draft is None:
            self.out.write(NO_DRAFT)
            return
        self.piece.edited = self.piece.result = None
        self.session.start_work(lambda: self._run(final_draft=False))

    def final(self) -> None:
        """``/final``: stitch and humanize the edited work into ``final.md``."""
        if not self._sync_brief():
            return
        if self.piece.edited is None:
            if self.piece.result is not None:
                self.out.write(
                    "This piece already has its final draft. /run writes it again from a new "
                    "outline; /new starts another piece."
                )
            else:
                self.out.write(NO_EDIT)
            return
        self.session.start_work(self._run)

    def run(self) -> None:
        """``/run``: do everything that is left, asking only for the outline's approval."""
        if not self._have_brief():
            return
        piece = self.piece
        if piece.result is not None:
            self._start_over()  # the piece was finished: write it again, from a new outline
        piece.goal = "final"
        if piece.plan is None:
            self.session.question = None
            self.session.start_work(self._plan)
        elif not piece.approved:
            self._show_outline(piece.plan)
            self.session.ask(APPROVE_QUESTION, self._on_approval)
        else:
            self.session.question = None
            self.session.start_work(self._run)

    def show_report(self) -> None:
        """``/report``: print ``report.md``."""
        path = self.project.report_path
        if not path.is_file():
            self.out.write(NO_REPORT)
            return
        self.out.write(path.read_text(encoding="utf-8").rstrip("\n"))

    def status_rows(self) -> list[tuple[str, str]]:
        """Where the piece is, for ``/status``."""
        piece = self.piece
        if self.interview is not None:
            brief = "being written: answer the questions"
        elif piece.brief is not None:
            brief = f"{self.project.brief_path.name}: {piece.brief.title or '(no title yet)'}"
        elif self.project.brief_path.exists():
            brief = f"{self.project.brief_path.name} (not read yet)"
        else:
            brief = "none"
        if piece.plan is None:
            outline = "not built"
        else:
            count = len(piece.plan.outline.sections)
            outline = f"{count} sections, " + ("approved" if piece.approved else "not approved")
        draft = "not written" if piece.draft is None else f"{len(piece.draft.split()):,} words"
        done = piece.result or piece.edited
        if done is None:
            loop = "not run"
        else:
            loop = f"{len(done.report.passes)} pass(es), stopped: {done.stop.value}"
        if piece.result is None:
            final = "not written"
        elif piece.result.text is None:
            final = "no text (rejected)"
        else:
            final = f"{self.project.final_path.name}, {piece.result.outcome.value}"
        rows = [
            ("Brief", brief),
            ("Outline", outline),
            ("Draft", draft),
            ("Edit loop", loop),
            ("Final text", final),
            ("Run folder", str(piece.run_dir) if piece.run_dir else "-"),
        ]
        if self.session.question is not None:
            rows.append(("Waiting for", self.session.question.prompt.splitlines()[0]))
        return rows

    def close(self) -> None:
        """Release the model clients, and remove the run folder if nothing was written to it."""
        self._settle()
        if self.components is not None:
            self.components.close()
            self.components = None
        self._drop_empty_run_dir()

    def _drop_empty_run_dir(self) -> None:
        folder = self.piece.run_dir
        if folder is not None and folder.is_dir() and not any(folder.iterdir()):
            folder.rmdir()
            self.piece.run_dir = None

    # ================================================================== the brief on disk

    def _have_brief(self) -> bool:
        if not self._sync_brief():
            return False
        if self.piece.brief is None:
            self.exit_code = 2
            self.out.write(NO_BRIEF)
            return False
        return True

    def _sync_brief(self) -> bool:
        """Bring the brief up to date with ``brief.toml``, which the user may have edited.

        Returns False, after saying why, if the file is there and does not load. A brief that
        changed puts the piece back to the start: the outline and the draft were for the old one.
        """
        path = self.project.brief_path
        if not path.is_file():
            return True
        try:
            text = path.read_text(encoding="utf-8")
            if text == self._brief_text:
                return True
            brief = Brief.from_toml(text)
        except (OSError, ValueError, KeyError, TypeError) as problem:
            self.exit_code = 2
            fresh = ", or type /new to start a fresh brief" if self.session.interactive else ""
            self.out.write(f"{path} does not load ({problem}). Fix it{fresh}.")
            return False
        self._brief_text = text
        if brief != self.piece.brief:
            self.piece.brief = brief
            self._start_over()
        return True

    def _save_brief(self, brief: Brief) -> None:
        path = self.project.brief_path
        path.parent.mkdir(parents=True, exist_ok=True)
        brief.save_toml(path)
        self._brief_text = brief.to_toml()
        self.piece.brief = brief

    def _start_over(self) -> None:
        """Keep the brief; drop the outline and everything made from it."""
        piece = self.piece
        piece.plan = piece.draft = piece.edited = piece.result = None
        piece.approved = False
        self.session.question = None

    def _edit_brief(self) -> bool:
        """Open ``brief.toml`` in the editor and read it back. False if that did not work."""
        path = self.project.brief_path
        if not path.is_file() and self.piece.brief is not None:
            self._save_brief(self.piece.brief)
        editor = self.session.editor or open_in_editor
        if not editor(path):
            self.out.write(
                f"No editor could be opened (set EDITOR). Edit {path} in another window "
                "instead."
            )
            return False
        return self._sync_brief()

    # ================================================================== planning

    def _plan(self) -> None:
        """Complete the brief, show what was worked out, then go on to the outline."""
        piece = self.piece
        components = self._components()
        if components is None or piece.brief is None:
            return
        self.session.set_state(RunState.PLANNING)
        components.forget_problems()
        self._working("Completing the brief")
        try:
            completed = components.planner.complete_brief(piece.brief)
        except Fault as fault:
            self._fail("Planning", fault)
            return
        finally:
            self._settle()
        if self._cancelled():
            return
        if completed != piece.brief:
            self._save_brief(completed)
        derived = tuple(describe_derived(completed))
        if derived and derived != piece.confirmed:
            self.out.write("The planner worked out the answers that were not given:")
            for line in derived:
                self.out.write(f"  {line}")
            self.out.write(f"They are in {self.project.brief_path}, marked derived.")
            if not self.session.assume_yes:
                self.session.ask(DERIVED_QUESTION, self._on_derived)
                return
        piece.confirmed = derived
        self._outline()

    def _outline(self, feedback: Sequence[str] = ()) -> None:
        """Build the outline, show it, and ask for approval."""
        piece = self.piece
        components = self._components()
        if components is None or piece.brief is None:
            return
        self.session.set_state(RunState.PLANNING)
        components.forget_problems()
        components.forget_reviews("outline", "draft", "final")
        self._working("Building the outline")
        try:
            plan = components.planner.plan(piece.brief, feedback)
        except Fault as fault:
            self._fail("Planning", fault)
            return
        finally:
            self._settle()
        if self._cancelled():
            return
        self._start_over()
        piece.plan = plan
        if plan.brief != piece.brief:
            self._save_brief(plan.brief)
        self._show_outline(plan)
        if self.session.assume_yes:
            self._approved()
        else:
            self.session.ask(APPROVE_QUESTION, self._on_approval)

    def _show_outline(self, plan: Plan) -> None:
        outline = plan.outline
        self.out.table(
            ["Section", "Key points (weight)", "Words", "Share of length", "Share of utility"],
            _outline_rows(outline),
            title=f"Outline: {outline.title}",
        )

    def _on_derived(self, session: Session, text: str) -> None:
        answer = text.strip().lower()
        if answer in YES:
            self.piece.confirmed = tuple(describe_derived(self.piece.brief or Brief()))
            session.start_work(self._outline)
        elif answer in EDIT:
            if self._edit_brief():
                session.start_work(self._plan)
            else:
                session.ask(DERIVED_QUESTION, self._on_derived)
        else:
            self.out.write("Answer yes to go on, or edit to change them in brief.toml.")
            session.ask(DERIVED_QUESTION, self._on_derived)

    def _on_approval(self, session: Session, text: str) -> None:
        answer = " ".join(text.strip().lower().split())
        if self.piece.plan is None:
            return
        if answer in YES:
            self.piece.approved = True
            if self.piece.goal == "final":
                session.start_work(self._run)
            else:
                self._approved()
        elif answer in EDIT:
            before = self.piece.brief
            if not self._edit_brief():
                session.ask(APPROVE_QUESTION, self._on_approval)
            elif self.piece.brief == before:
                self.out.write("The brief did not change.")
                session.ask(APPROVE_QUESTION, self._on_approval)
            else:
                session.start_work(self._plan)
        elif answer in REPLAN:
            goal, before = self.piece.goal, self.piece.brief
            if not self._sync_brief():
                session.ask(APPROVE_QUESTION, self._on_approval)
                return
            self.piece.goal = goal
            if self.piece.brief != before:  # brief.toml was edited by hand in the meantime
                session.start_work(self._plan)
            else:
                session.start_work(lambda: self._outline(REPLAN_FEEDBACK))
        else:
            self.out.write(
                "Answer yes to go on, edit to change brief.toml, or re-plan for another outline."
            )
            session.ask(APPROVE_QUESTION, self._on_approval)

    def _approved(self) -> None:
        self.piece.approved = True
        if self.piece.goal == "final":
            self._run()
        else:
            self.session.set_state(RunState.READY)
            self.out.write(
                "The outline is approved. Type /draft to write the draft, or /run to do the rest."
            )

    def _have_outline(self) -> bool:
        piece = self.piece
        if piece.plan is None:
            self.out.write(NO_OUTLINE)
            return False
        if not piece.approved:
            piece.goal = "plan"
            self._show_outline(piece.plan)
            self.session.ask(APPROVE_QUESTION, self._on_approval)
            return False
        return True

    # ================================================================== drafting (on its own)

    def _draft(self) -> None:
        """Write the draft and check its title and headings, asking again as the Controller
        would (up to ``r_max`` times) when they do not match the outline."""
        piece = self.piece
        components = self._components()
        if components is None or piece.plan is None:
            return
        plan = piece.plan
        self.session.set_state(RunState.DRAFTING)
        components.forget_problems()
        components.forget_reviews("draft", "final")
        feedback: tuple[str, ...] = ()
        text = None
        tries = components.parameters.r_max + 1
        for attempt in range(1, tries + 1):
            self._working("Drafting")
            try:
                candidate = components.drafter.draft(plan.outline, plan.brief, feedback)
            except Fault as fault:
                self._fail("Drafting", fault)
                return
            finally:
                self._settle()
            if self._cancelled():
                return
            try:
                structure = components.segmenter.segment(candidate, plan.outline)
                faults = tuple(structure.check_invariants(plan.outline))
                if not faults and not structure.body_paragraphs:
                    faults = ("the draft has a title and headings but no body text",)
            except HeadingFault as fault:
                faults = fault.faults or (str(fault),)
            if not faults:
                text = candidate
                break
            if attempt < tries:
                self.out.write(
                    f"The draft's headings do not match the outline ({'; '.join(faults)}). "
                    "Drafting again."
                )
            feedback = faults
        self.session.set_state(RunState.READY)
        if text is None:
            self.out.write(
                f"The draft still did not match the outline after {tries} tries "
                f"({'; '.join(feedback)}). Type /draft to try again."
            )
            return
        piece.draft = text
        saved = ""
        if piece.run_dir is not None:
            path = piece.run_dir / DRAFT_FILE
            path.write_text(text, encoding="utf-8")
            saved = f" and saved to {path}"
        self.out.write(
            f"The draft is written ({len(text.split()):,} words){saved}. Type /edit to measure "
            "and reshuffle it, or /run to do the rest."
        )

    # ================================================================== the run

    def _run(self, final_draft: bool = True) -> None:
        """One ``Controller.run`` from the approved plan (and the draft, if there is one)."""
        piece = self.piece
        components = self._components()
        if components is None or piece.plan is None or piece.run_dir is None:
            self.exit_code = 2
            return
        repeat = final_draft and piece.edited is not None
        controller = components.controller(final_draft=final_draft, repeat=repeat)
        components.forget_problems()
        components.forget_reviews("final", *(("draft",) if piece.draft is None else ()))
        self._quiet, self._deferred = repeat, not final_draft
        self._drafts = 1 if piece.draft is not None else 0
        if final_draft:
            folder = piece.run_dir
            if (folder / "run.json").exists():  # this piece was run before: keep that record
                folder = self.project.new_run_dir()
        else:
            folder = fresh_dir(piece.run_dir, EDIT_LOOP_DIR)
        try:
            result = controller.run(
                piece.plan.brief,
                folder,
                plan=piece.plan,
                draft=piece.draft,
                progress=self._progress,
                should_cancel=self.session.cancel_requested.is_set,
            )
        finally:
            self._settle()
        components.save_review(result.record_dir)
        if final_draft:
            self._deliver(result, show_chart=not repeat)
        else:
            self._edited(result)

    def _progress(self, event: Progress) -> None:
        self._settle()
        state = event.state
        if event.kind is ProgressKind.STATE:
            if state in (State.DELIVERED, State.REJECTED):
                if not self._deferred:
                    self.session.set_state(RunState(state.value))
                return
            if state is State.FINALIZING:
                if self._deferred:
                    return
                self._quiet = False
            if self._quiet:
                return
            self.session.set_state(RunState(state.value))
            label = _STATE_LABELS.get(state)
            if state is State.DRAFTING:
                self._drafts += 1
                if self._drafts > 1:  # the Controller is back in Drafting, for a redraft
                    label = "Drafting again"
            if label:
                self._working(label)
        elif event.kind in (ProgressKind.PASS, ProgressKind.NOTE) and not self._quiet:
            self.out.write(event.message)

    def _on_text(self, piece: str) -> None:
        """The Drafter's text, as it is written."""
        if self._stream is None:
            self._settle()
            self._stream = self.out.open_stream()
        self._stream.write(piece)

    def _on_review(self, kind: str, text: str) -> None:
        """A review has started (``working``) or has something to show (``line``)."""
        if kind == "working":
            self._working(text)
        else:
            self._settle()
            self.out.write(text)

    def _edited(self, result: RunResult) -> None:
        """The edit loop ran on its own (``/edit``): show what it did and wait for ``/final``."""
        components = self.components
        self.session.set_state(RunState.READY)
        notes = [note for note in result.report.notes if note != DEFERRED_NOTE]
        if result.text is None or result.cancelled:
            if result.cancelled:
                self.out.write("The edit loop was stopped. Type /edit to run it again.")
            else:
                self.out.write("The edit loop could not run, so there is nothing to finalize.")
                for note in notes:
                    self.out.write(f"  {note}")
            self._show_problems(components)
            return
        self.piece.edited = result
        self._show_chart(result)
        count = len(result.report.passes)
        self.out.write(
            f"The edit loop ended after {count} pass(es). So far the run is "
            f"{result.outcome.value}."
        )
        for note in notes:
            self.out.write(f"  {note}")
        self._show_problems(components)
        self.out.write("Type /final to stitch and humanize it into final.md.")

    def _deliver(self, result: RunResult, show_chart: bool = True) -> None:
        """Write ``final.md`` and ``report.md`` and print the outcome."""
        components = self.components
        project = self.project
        self.piece.result, self.piece.edited = result, None
        if show_chart:
            self._show_chart(result)
        usage = components.usage() if components is not None else []
        parameters = components.parameters if components is not None else None
        project.report_path.parent.mkdir(parents=True, exist_ok=True)
        if result.text is not None:
            text = result.text if result.text.endswith("\n") else result.text + "\n"
            project.final_path.write_text(text, encoding="utf-8")
        report = render_report(
            result,
            usage,
            parameters=parameters,
            final_path=project.final_path if result.text is not None else None,
            review=components.review_log if components is not None else None,
            review_requested=components.review_requested if components is not None else False,
        )
        project.report_path.write_text(report, encoding="utf-8")
        if result.text is not None:
            self.out.write(
                f"Saved the final text to {project.final_path} "
                f"({len(result.text.split()):,} words) and the report to {project.report_path}."
            )
        else:
            self.out.write(
                f"No text was produced, so {project.final_path.name} was not written. The "
                f"report is in {project.report_path}."
            )
        self.out.write(outcome_line(result.outcome))
        for note in result.report.notes:
            self.out.write(f"  {note}")
        if result.outcome in (Outcome.PARTIAL, Outcome.REJECTED):
            self._show_problems(components)
        self.exit_code = exit_code(result.outcome)
        if result.cancelled:
            # The piece is not finished: keep the approved outline, so /run can write it again.
            self.piece.result = None
            self.session.set_state(RunState.READY)
            self.out.write(f"The run was stopped. Its record is in {result.record_dir}.")
            if self.session.interactive:
                self.out.write("Type /run to run it again from the approved outline.")

    def _show_chart(self, result: RunResult) -> None:
        report = result.report
        if report.passes and report.final is not None:
            self.out.write("Signal per paragraph:")
            self.out.write(signal_chart(report.passes[0].measurement, report.final))

    def _show_problems(self, components: Components | None) -> None:
        if components is not None:
            for line in components.problems():
                self.out.write(line)

    # ================================================================== helpers

    def _components(self) -> Components | None:
        """The components of this piece, built on first use and again if the settings changed.

        Says why and returns None when the settings do not load or a key is missing.
        """
        try:
            settings = load_settings(project_dir=self.project.root)
        except SettingsError as problem:
            self.exit_code = 2
            self.out.write(f"The settings do not load: {problem} Run `shannon config show`.")
            return None
        if self.session.review is not None:  # shannon run --review / --no-review
            settings = replace(
                settings, review=replace(settings.review, enabled=self.session.review)
            )
        mark = (
            settings.writers,
            settings.scorer,
            settings.roles,
            settings.parameters,
            settings.review,
        )
        if self.components is not None and mark == self._settings_mark:
            return self.components
        if self.components is not None:
            self.components.close()
            self.components = None
        if self.piece.run_dir is None:
            self.piece.run_dir = self.project.new_run_dir()
        factory = self.session.components_factory or assemble.build_components
        try:
            components = factory(settings, self.piece.run_dir / CACHE_FILE)
        except SetupProblem as problem:
            self.exit_code = 2
            self.out.write(str(problem))
            self._drop_empty_run_dir()
            return None
        components.stream_to(self._on_text)
        components.review_to(self._on_review)
        for note in components.notes:
            self.out.write(note)
        self.components, self._settings_mark = components, mark
        return components

    def _working(self, label: str) -> None:
        """Show ``label`` as a progress line until the next thing happens."""
        self._settle()
        spinner = self.out.progress(label)
        spinner.__enter__()
        self._spinner = spinner

    def _settle(self) -> None:
        """End the progress line and the streamed text, if either is open."""
        if self._stream is not None:
            stream, self._stream = self._stream, None
            stream.close()
        if self._spinner is not None:
            spinner, self._spinner = self._spinner, None
            spinner.__exit__(None, None, None)

    def _cancelled(self) -> bool:
        if not self.session.cancel_requested.is_set():
            return False
        self.session.set_state(RunState.READY)
        self.exit_code = 2
        self.out.write(STOPPED)
        return True

    def _fail(self, what: str, fault: BaseException) -> None:
        """A step before the run failed: say why in plain words, and what to do next."""
        self._settle()
        self.session.set_state(RunState.READY)
        self.exit_code = 2
        problems = self.components.problems() if self.components is not None else []
        if problems:
            for line in problems:
                self.out.write(line)
            return
        missing = getattr(fault, "missing", ())
        if isinstance(fault, PlanningFault) and missing:
            names = " and ".join(_MISSING.get(name, name) for name in missing)
            then = "type /plan" if self.session.interactive else "run the command again"
            self.out.write(
                f"The brief has no {names}, and the planner could not work it out. Add it to "
                f"{self.project.brief_path}, then {then}."
            )
            return
        text = str(fault).rstrip(".")
        command = "/draft" if what == "Drafting" else "/plan"
        again = f"Type {command}" if self.session.interactive else "Run the command again"
        self.out.write(f"{what} failed: {text}. {again} to try again.")


_MISSING = {"overall_thought": "overall thought", "reader_goal": "reader's goal"}

_BRIEF_LABELS = (
    ("title", "Title"),
    ("form", "Kind of piece"),
    ("target_length", "Length (words)"),
    ("overall_thought", "Overall thought"),
    ("reader_goal", "Reader's goal"),
    ("reader", "Reader"),
    ("reader_knows", "What the reader already knows"),
    ("reader_wants", "What the reader wants to know"),
)


def _brief_rows(brief: Brief) -> list[tuple[str, str, str]]:
    rows = []
    for name, label in _BRIEF_LABELS:
        value = getattr(brief, name)
        if value in ("", None):
            rows.append((label, "(not given)", "-"))
        else:
            rows.append((label, str(value), brief.origin_of(name).value))
    for number, heading in enumerate(brief.headings, start=1):
        points = "\n".join(
            f"- {point.statement}" + (" (derived)" if point.origin is Origin.DERIVED else "")
            for point in heading.key_points
        )
        value = heading.text + (f"\n{points}" if points else "\n(no key points yet)")
        rows.append((f"Heading {number}", value, heading.origin.value))
    if not brief.headings:
        rows.append(("Headings", "(not given)", "-"))
    words = len(brief.source_material.split())
    rows.append(("Source material", f"{words:,} words" if words else "(none)", "-"))
    return rows


def _outline_rows(outline: Outline) -> list[tuple[str, str, str, str, str]]:
    rows = []
    shares = zip(outline.length_shares(), outline.utility_shares(), strict=True)
    for index, (section, (length, utility)) in enumerate(
        zip(outline.sections, shares, strict=True)
    ):
        name = f"Opening: {section.heading}" if index == 0 else f"{index}. {section.heading}"
        points = "\n".join(
            f"{point.statement} ({point.weight:g})" for point in section.key_points
        )
        rows.append(
            (
                name,
                points or "(none)",
                str(section.length_budget),
                f"{length:.0%}",
                f"{utility:.0%}",
            )
        )
    rows.append(("Total", "", str(outline.total_length), "100%", "100%"))
    return rows


# ====================================================================== the command handlers


def new_command(session: Session, args: str) -> None:
    session.writing.new()


def brief_command(session: Session, args: str) -> None:
    if other_type_in_use(session, "/brief"):
        return
    session.writing.show_brief(args)


def plan_command(session: Session, args: str) -> None:
    if other_type_in_use(session, "/plan"):
        return
    session.writing.plan()


def draft_command(session: Session, args: str) -> None:
    if other_type_in_use(session, "/draft"):
        return
    session.writing.draft()


def edit_command(session: Session, args: str) -> None:
    if other_type_in_use(session, "/edit"):
        return
    session.writing.edit()


def final_command(session: Session, args: str) -> None:
    if other_type_in_use(session, "/final"):
        return
    session.writing.final()


def run_command(session: Session, args: str) -> None:
    session.writing.run()


def report_command(session: Session, args: str) -> None:
    session.writing.show_report()


HANDLERS = {
    "new": new_command,
    "brief": brief_command,
    "plan": plan_command,
    "draft": draft_command,
    "edit": edit_command,
    "final": final_command,
    "run": run_command,
    "report": report_command,
}
