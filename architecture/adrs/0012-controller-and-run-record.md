# 0012. The Controller: retries, what is delivered after a fault, cancelling, and the record

Status: accepted (2026-12-07)

## Context

The Controller (`shannon_writer.core.controller`) runs a piece from brief to final text: the
specification's Algorithm 1, the loop control of Section 5.5, the states of Figure 3 and the
faults of Table 5 (GL-1 to GL-4, LP-1 to LP-3). The specification fixes the loop and the four
outcomes. It leaves open where retries live when a component already retries, what exactly is
delivered when a step fails, what cancelling means, and what the record looks like on disk. In
two places following Table 5 to the letter would break GL-1, so the choice is recorded here.

## Decision

1. **The Controller is handed everything.** `Controller(planner=, drafter=, measurer=,
   finalizer=, ...)` takes each component behind its interface; `run(brief, record_dir, ...)` is
   the same as a function. The Segmenter and the Restructurer default to the real ones. Final
   draft mode is one injected callable, a `Finalizer` (`modes.finalize.Finalizer` is one): given
   the edited structure, its measurement, the brief and the outline, it returns the final text,
   the text's own measurement and notes. Stitching, humanizing and the FD-4 check belong to it, not
   to the Controller.

2. **A `PlanningFault` is the "outline fails its checks" fault.** A fault that names missing
   answers ends the run as Rejected at once (Table 5, row 1). Any other `PlanningFault` is
   re-planned with the fault's lines as feedback (`fault.faults` if it has them, else its
   message) and, when the fault carries the failed `plan`, with that plan's completed brief. The
   Controller always checks `Outline.problems()` (PL-4) itself and runs an optional
   `outline_check(outline, parameters)` for PL-5 and PL-6, so the arithmetic lives in one place
   (`modes.planner.check_outline`). After `r_max` re-plans the run is Rejected and the note
   names the failing section. A Planner that already re-plans inside `plan` should be built with
   `r_max = 0`, or a hopeless outline is tried `(r_max + 1) ** 2` times.

3. **Scoring retries are per call, and can be turned off.** A `measure` or `pair_table` call that
   raises `ScoringFault`, or whose answer fails the Controller's own checks (IF-1), is made again
   up to `scoring_retries` times; the default is `t_max` (Table 5). A Measurer that already
   retries each request `t_max` times should be paired with `scoring_retries=0`, so no request
   is tried more often than IF-4 allows.

4. **The Controller checks every score and computes the statistics itself.** Whatever the
   Measurer returns, the Controller checks that the structure is the one it gave (ME-7), that
   every utility is on the metric's scale with a reason that agrees with it, that `repeats`
   names an earlier sentence and key points exist, that every disjointedness is in [0, 1] and
   the title's is 1 (GL-3, IF-1, ME-5). It then builds the `Measurement` from those scores with
   the run's own parameters, so the statistics in the record can always be recomputed from the
   scores beside them.

5. **A text is only ever built from a structure that has a valid measurement of its own
   (GL-1).** This decides three cases Table 5 words loosely:
   - The *first* measurement cannot be obtained: the run is **Rejected**, not Partial. Table 5
     says Partial, but Partial delivers a text, and the only text there is has never been
     measured. This is a departure from the letter of Table 5.
   - A *later* measurement cannot be obtained: the pass is abandoned and the structure of the
     last pass that was measured is kept. The reshuffle made by that pass is therefore dropped,
     because its result was never measured. This is how "abandon the pass, keep the previous
     structure" is read.
   - The pair table cannot be obtained, or the reshuffle fails or returns something that breaks
     an invariant or that its own operations do not reproduce: the pass's measured structure is
     kept (IF-2). All three are Partial.

6. **A pass is one measurement of the loop.** Every valid measurement gets a `PassRecord`,
   numbered from 1. A pass that redrafts, stops, or is abandoned after measuring has no pair
   table and no operations, and says why in its notes. An abandoned measurement has no pass
   record (there is nothing to put in it) and is listed in `run.json`.

7. **Redrafts.** One redraft is one round: every missing key point, one Drafter call per
   section, and one more measurement, which is what makes Proposition 1's count of
   `k_max + r_max + 1` measurements hold. New text is cut into paragraphs and sentences by the
   run's own Segmenter (the text is placed under its heading in an otherwise empty copy of the
   work) and added at the end of its section; the next reshuffle places it. New identifiers are
   `r<round>p<n>` and `r<round>s<n>`, checked against every identifier the run has used. A round
   that adds no text (the Drafter fails, or its text contains a heading) ends the run as Partial
   at once rather than measuring the same structure again. (Changed by ADR 0016: a key point
   still missing with no redraft left, or a round that adds no text, now marks the run Partial
   and the pass carries on to the stability test and the reshuffle.)

8. **Stability and the best structure.** `is_stable` is Equation 4 with a slack of 1e-9, so a
   change exactly on its tolerance passes. `M_prev` is the measurement before the latest
   reshuffle, as in Algorithm 1, and the pass it came from is recorded. "Changed nothing" and
   "seen before" use `Structure.same_as`, which ignores scores and paragraph identifiers. On a
   repeat, the best structure is chosen by noise, then mean disjointedness, then smoothness, and
   the earliest pass wins a tie.

9. **The finalizer failing is Partial.** If the finalizer raises a `Fault` or returns no text,
   the Controller delivers the edited structure as the Segmenter renders it and marks the run
   Partial, whatever the loop's own result was, so that a run whose final draft was never
   written is not presented as Converged or Bounded.

10. **Cancelling.** `should_cancel` is asked between steps. Once it answers yes no further
    component is called. If a structure has been measured, the run ends as Partial and the text
    is the last measured structure as rendered; if not, it ends as Rejected. `RunResult.cancelled`
    and `run.json`'s status say that it was cancelled. The specification has no fifth outcome,
    and GL-4 requires one of the four.

11. **States.** The states are Figure 3's. Three transitions the figure does not draw are used:
    Drafting to Rejected and Measuring to Rejected (Table 5 and point 5 above), and Reshuffling
    to Finalizing, because "changed nothing" and "seen before" are found right after a reshuffle.
    A cancelled run goes from wherever it was to its end state.

12. **The record.** A folder of JSON: `run.json` (the journal: status, states entered, why the
    loop stopped and which pass it compared with, every planning and drafting attempt with its
    feedback, every redraft with its text and the identifiers it added, every abandoned step,
    the hash of every structure in `seen`), `brief.json`, `parameters.json`, `outline.json`,
    `passes/pass-NNN.json`, `final.json` (the text, its FD-4 measurement, the finalizer's
    notes) and `report.json`. Nothing in it depends on the clock or the folder's name, so the
    same scripted components write the same bytes. Files are written whole (to a temporary file,
    then moved), and `run.json` and the pass files are rewritten as the run goes, so a cancelled
    or crashed run leaves a record that loads. A folder holds one run. An exception that is not
    a `Fault` is a bug: it passes through, after `run.json` is marked `failed`.

13. **Replay.** The structure handed to the Measurer never carries scores. For a pass with a
    pair table, `reshuffle(record.structure, record.measurement, record.pair_table, parameters)`
    equals the next pass's structure once `without_scores()` is applied to both, except where
    `run.json` lists a redraft after that pass (the redraft's paragraphs follow), and for the
    last pass of the loop. (ADR 0023 keeps this true for a run that fixes its last paragraph:
    the mark is on the paragraph in the recorded structure, not a fifth input.)

## Consequences

- `shannon check` can make every check of the specification's Table 6 from the folder alone;
  `RunRecord.load` reads it.
- Whoever assembles a real run chooses `scoring_retries` (0 with `ModelMeasurer`, which retries
  through the scoring model) and how the Planner is built (see point 2).
- A scorer outage in the middle of a run costs the last reshuffle, not the run.
- `Report.counts` holds the Controller's own totals (calls, passes, reshuffles, scores asked
  for); request and token totals from the model clients are added through `usage`.
