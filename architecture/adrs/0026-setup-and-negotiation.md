# 0026. Setup and negotiation of a persuasive run

Status: accepted (2026-12-20)

## Context

A persuasive run begins with setup (Section 5.2 of the persuasive writing flow specification):
the benefit, the persona and the promise are fixed. Then comes negotiation (Section 5.3,
Algorithm 2, NG-1 to NG-8): the Writer and the simulated Reader agree on a thesis and on the
truths that prove it, before any of the article is written. The code is
`shannon_writer.persuasive.negotiation`, built on the Reader and `WriterRole` (ADR 0024) and the
run state (ADR 0025). The specification leaves open how the two phases are split into requests,
what the Writer is shown, what counts as a usable revision, what happens to the Writer's answer
after a negotiation's last round, and how the phase hands over to the writing loop. This records
those choices.

## Decision

- **Setup and negotiation are two functions, joined by a third.** `setup_selection` asks the
  Writer and fixes the selection. `negotiate` runs Algorithm 2. `setup_and_negotiate` calls both
  and is what a run calls first. They are separate because the Reader is built with its persona's
  soul document, and the persona may be the Writer's choice: `setup_and_negotiate` takes
  `make_reader(soul_document)` and builds the Reader once the persona is known. `negotiate`
  refuses a Reader whose soul document is not the chosen persona's.
- **Setup is one request to the Writer.** The Writer chooses whichever of the benefit and the
  persona is open, gives a reason for each choice, and words the promise in the same reply,
  which matches the count of Section 9.3 (one request for the selection). It is shown every
  benefit, every persona with its soul document, the truths (so it can choose a pair the truths
  can carry; RL-3 allows it) and which values are fixed. The reply has the same five fields
  whatever is fixed, because the strictest providers want every field required. For a fixed
  value the reply must repeat the fixed identifier or leave it empty, and its reason is ignored
  and recorded as `null`; naming another benefit or persona is an unusable reply, since the
  promise would then be worded for the wrong one.
- **What is fixed is a `Defaults`.** The choices of IN-4 fixed for a run are held in the
  project's `Defaults` type: `fixed_choices(project, benefit=..., ...)` puts the values given
  when the run is started over the project's defaults (PJ-5), and its `to_dict()` is the `fixed`
  field of `run_start`. A fixed length sizes the first selection (Equation 1) in place of the
  parameters' length.
- **The random source is passed in.** Every draw is `rng.choice(state.untried)`, over the truths
  not yet tried in project order, so a seeded `random.Random` repeats a run. The `draw` entry
  records the start, the truth, whether it was fixed and the candidates (NG-1).
- **A decision carries its revision.** After a *no* to the thesis the Writer is asked once, for
  the case, the reason and, for (a) and (b), the revised truths and thesis, as Table 9's
  negotiation decision holds them. Algorithm 2's "decide" and "revise" are one request.
- **Three checks beyond PI-1 keep a revision from being a repeat.** A case (a) decision must
  change the set of selected truths (NG-4 (a): "the Writer changes S"); a case (b) decision must
  change the truths or the wording; and a new ordering after a *no* to the truths must not be the
  order the Reader refused. Each is an unusable reply, asked for again with the reason. Without
  them a round can be spent sending the Reader what it just refused. A case (c) reply's truths
  and thesis are ignored, since case (c) revises nothing.
- **The Writer still answers a negotiation's last *no*.** After the last round's *no* to the
  thesis the Writer's decision is asked for and recorded, as NG-4 and the conformance check of
  Table 12 ("every *no* ... is followed by a recorded decision") require. After the last round's
  *no* to the truths the Writer's new ordering is asked for and recorded too, as Algorithm 2
  does. In both cases no further round follows (NG-6). The state accepts both (ADR 0025). The
  cost is one Writer request per exhausted negotiation; the gain is a record that shows what the
  Writer judged and would have tried next, which is what a human reads after a failed run.
- **The phase ends at agreement, before the outline.** On agreement `negotiate` writes the
  `agreement` entry and returns it with its `seq`. It does not call `RunState.start_outline()`:
  the writing loop does, and writes the `outline_change` (`start`) that refers to the agreement.
- **Failure is a result, not an exception.** No agreement after `max_starts` starts, or no untried
  truth left, is `NegotiationResult(outcome=rejected, reason="no agreement")`. A `ReaderFault` or
  `WriterRoleFault`, in setup or negotiation, is `rejected` with the reason `fault` and the fault
  itself; its `fault` entry is already written and no second one is. `should_cancel` is checked
  before every request to a model, and a cancel is `cancelled` with the reason `stopped`. Each
  start that did not agree adds a plain sentence to `notes`, for the report and `run_end`.
- **The Writer is not shown earlier starts.** Each start's proposal is made from the starting
  truth, the truths, the benefit, the promise and the soul document. Showing the theses and
  reasons of abandoned starts might help the Writer avoid them, but it would also pull every
  start towards the first one's framing, and starts are meant to differ (NG-1).

## Consequences

- The run command calls `setup_and_negotiate(state, make_reader, writer, record, rng=...,
  fixed=..., should_cancel=...)` after writing `run_start`, and on `agreed` hands the same state
  to the writing loop, which starts the outline. On `rejected` or `cancelled` it writes `run_end`
  with the outcome `rejected` and the result's reason.
- The Reader receives at most `2 * max_starts * max_rounds` requests, not counting retries
  (Proposition 1). `tests/test_persuasive_negotiation.py` checks the bound at its limit for
  several limits, and that the record of each run replays.
- The prompts are `negotiation-select.md`, `negotiation-propose.md`, `negotiation-decide.md`,
  `negotiation-order.md` and `negotiation-reorder.md` in `shannon_writer/persuasive/prompts/`.
