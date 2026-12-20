"""The stage of a persuasive run, named as the states of Figure 2 of the specification.

The harness shows the stage on its status line while a run goes on. There is one source of truth
for it: the run's own state (``RunState.phase``), read each time the record gets an entry, which
is also what the progress lines come from. The stage adds only what the state does not know,
that the run has gone on to editing and then to the verdict on the final text, which the
``handover`` entry and the Reader's last ``verdict`` request show.
"""

from __future__ import annotations

from shannon_writer.persuasive.state import Phase

SETUP = "Setup"
THESIS_NEGOTIATION = "Thesis negotiation"
TRUTH_NEGOTIATION = "Truth negotiation"
WRITING = "Writing"
PAUSED = "Paused"
ENDING = "Ending"
REVISING = "Revising"
EDITING = "Editing"
FINAL_VERDICT = "Final verdict"
STOPPED = "Stopped"

STAGES = (
    SETUP,
    THESIS_NEGOTIATION,
    TRUTH_NEGOTIATION,
    WRITING,
    PAUSED,
    ENDING,
    REVISING,
    EDITING,
    FINAL_VERDICT,
)
"""The states of Figure 2 that a run is in while it works, in the order it passes through them
(a stop ends the run in ``Stopped``, which is not listed)."""

_BY_PHASE = {
    Phase.SETUP: SETUP,
    Phase.THESIS_NEGOTIATION: THESIS_NEGOTIATION,
    Phase.TRUTH_NEGOTIATION: TRUTH_NEGOTIATION,
    Phase.WRITING: WRITING,
    Phase.PAUSED: PAUSED,
    Phase.ENDING: ENDING,
    Phase.REVISING: REVISING,
    Phase.STOPPED: STOPPED,
}


def stage_of(phase: Phase | None, *, final_verdict_asked: bool = False) -> str:
    """The name of the stage for a run in ``phase`` (``None`` before the run has a state).
    Once the draft is handed over the run is Editing, and it is at the Final verdict from the
    Reader's request for the verdict on the final text."""
    if phase is None:
        return SETUP
    if phase is Phase.HANDED_OVER:
        return FINAL_VERDICT if final_verdict_asked else EDITING
    return _BY_PHASE[phase]
