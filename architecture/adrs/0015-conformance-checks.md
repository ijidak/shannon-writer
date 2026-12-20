# 0015. The conformance checks: how each row of Table 6 is read, and runs that end early

Status: accepted (2026-12-07)

## Context

The specification's Section 9.1 says a run conforms if its record passes the checks of Table 6,
and that every check can be made from the record alone, without calling a model again.
`shannon check` (`shannon_writer.check.commands`) makes those checks with
`shannon_writer.core.conformance`, on the record folder the Controller writes (ADR 0012).

Table 6 gives each check in one line. Turning a line into code means deciding what in the
record it reads, what "passes" means when the program departs from the letter of the
specification in a recorded way, and what to say about a run that never reached the part a check
is about. Several requirements in a row also cannot be fully seen in the record.

## Decision

1. **Three results, not two.** A check *passes*, *fails* (with one finding per problem: where,
   what was expected, what was found), or is *not applicable*, with the reason. A run conforms
   when no check fails; "not applicable" is not a failure. `shannon check` exits 0 when no check
   failed, 1 when one did, and 2 when there was no record to check (or it could not be read).

2. **The checks follow the program as built.** Where an ADR records a departure from the letter,
   the check agrees with the code and names the ADR in its `basis`:
   - ADR 0008: values within 1e-9 are equal; a zero median skips split and merge; a repeat is
     judged against the order after reordering; a section larger than `r_exact` is held only to
     "no rise", not to the best order; `known` sentences are always removed.
   - ADR 0019 (added later): the RS-1 check uses the reorder margin `eps_r` recorded in
     `parameters.json`, and 0 for a record made before the margin existed. A section that was
     reordered must have gone to its best order (if it has at most `r_exact` paragraphs) with a
     fall in cost of more than `eps_r`; a small section may keep its order when its best order is
     cheaper by `eps_r` or less.
   - ADR 0012: a run whose first measurement fails is Rejected; stability (Equation 4) has a 1e-9
     slack and the pass it compared with is recorded; redrafted paragraphs enter under their own
     identifiers at the end of their section; a cancelled run, or one whose finalizer failed,
     delivers the edited structure as rendered and is Partial.
   - ADR 0010: utilities are on the metric's scale (-1 to 3 as shipped); titles and headings carry
     fixed scores.
   - ADR 0007: paragraphs are blocks between blank lines, so the draft and the final text are cut
     the way the program cut them.
   - ADR 0013: the final check's noise condition is absolute (at most `nu_max`), and when it
     fails the stitched text, or the rendering, is delivered with a note.
   - ADR 0002: `known` is a reason a score of zero or less may give.

3. **One check per row of Table 6, in its order, then one more.** The extra check is GL-4 and
   FD-5, which no row covers: the run ended (`run.json` says finished or cancelled), the report
   exists, its passes are the pass files, and its final structure is the pass the final text was
   built from. Without it a record whose report disagreed with its pass files would pass.

4. **The checks do not overlap.** Each reads its own part of the record, so a record corrupted in
   one way fails one check, and the tests show that for every check:
   - *GL-2 (replay)* compares structures, exactly, identifiers included: the Restructurer's output
     for each pass, the recorded operations applied in order, and the next pass's structure (with
     a redraft's paragraphs inserted where `run.json` says they went). It does not compare the
     operations' recorded scores.
   - *RS-1, RS-2, RS-3/RS-4* each re-derive their own step from the scores and the parameters,
     working from the recorded operations of the steps before it: the costs and best order from
     the pair table, the set of sentences to remove, the thresholds, the balancing boundary and the
     neighbour with the lower link. Each also checks that its operations carry the scores that
     justified them (Table 4: an operation holds "the scores that justified it") and that its step
     came in RS-6's order.
   - *GL-3/IF-1* checks ranges (the scale, [0, 1], the title's 1, the pair tables, key points that
     exist) and that the statistics stored beside the scores are the ones the scores give.
     *ME-2/ME-3* checks the reasons: a reason for every score of zero or less, and a repeat that
     names a sentence before it.

5. **What the record cannot show.**
   - *ME-2* ("each utility request carries the preceding text"): the requests are not recorded.
     The check verifies what the record can show: every repeat names a sentence that came before
     it in the order measured.
   - *PL-3*: `brief.json` holds the brief as the Planner completed it, not as the user first gave
     it. The check compares the brief's headings with the outline's and every structure's, in
     order; a Planner that reworded a supplied heading and still marked it supplied could not be
     caught from the record.
   - *RS-5*: the accepted draft's text (in `run.json`) is segmented again with the program's
     `MarkdownSegmenter`, and must give the first pass's structure exactly. A run made with another
     Segmenter (some tests inject one) fails this check, as it should: its sentences cannot be
     traced back to the draft.
   - *FD-2 and FD-3* (meaning kept, machine phrasing removed): a judgement only a model can make.
     The check covers what the row says: the final text has the edited structure's paragraphs, in
     order, with its title and headings word for word (FD-1, the heading part of FD-3), and FD-4's
     measurement, whose signal floor is the record's evidence that no signal was dropped.
   - *LP-1 to LP-3*: Algorithm 1 is walked again over the recorded passes with the scores
     recomputed (missing key points and redrafts, stability, `k_max`, a reshuffle that changed
     nothing, a repeat and the best structure seen). Scorer faults and cancelling cannot be worked
     out from scores; where the walk finds the loop should have gone on, the check requires that
     `run.json` records the abandoned step or the cancellation at exactly that point.

6. **Runs that end early.** What does not apply, and why, is said in the check's summary:

   | How the run ended | Not applicable |
   |---|---|
   | Rejected while planning | everything but the record check (no outline, nothing drafted) |
   | Rejected while drafting, or its first measurement failed | everything that needs a measurement; the outline's spread and headings are still checked |
   | A pair table or a reshuffle failed, the redraft gave no text, or `k_max` is 0 | the reshuffle checks (replay, RS-1 to RS-4) |
   | Partial with a key point still missing | RS-1 to RS-4 (the replay of the redraft still applies) |
   | Cancelled, or the finalizer failed | nothing extra; FD-2 to FD-4 are said to have nothing to check, because the edited structure was delivered as it stands |

   A key point the draft never covered passes DR-1 only when the run is Partial and the last
   measurement still lists it missing, which is the behaviour Table 5 asks for.

   (Changed by ADR 0016: a run with a key point still missing, or whose redraft gave no text,
   no longer stops there. It carries on and reshuffles, so its RS checks apply; the stopping
   check expects `run.json` to list those passes under `carried_on` and the outcome to be
   Partial; and DR-1 also accepts a key point that `carried_on` names.)

   (Added by ADR 0023: a run that fixed its last paragraph gets one more check after these,
   `fixed-paragraph`, and the PL-6 cap on the opening is not applied to an outline with no
   heading.)

7. **Finding the most recent run.** With no folder, the newest folder under
   `.shannon/runs/` of the project in the current folder is checked (`Project.runs_dir`, ADR
   0003). Folder names are `<date>_<time>` with `-2`, `-3` ... for runs started in the same
   second, so they are ordered by date and time and then by that number (not as strings, where
   `-10` would sort before `-2`). The record is that folder, or, if `run.json` is not directly in
   it, its one subfolder that holds a `run.json`.

## Consequences

- A real run can be checked after the fact with `shannon check`; a failing line says exactly
  which pass, section, paragraph or sentence is wrong and what was expected.
- The checks are an independent implementation of the specification's rules, so a bug in the
  Restructurer or the Controller shows up as a failed RS or LP check even when replay passes.
- A finalizer that does not measure its text, or that delivers a text outside FD-4's tolerance
  without saying so, fails FD-4. The scripted `FakeFinalizer` of the Controller's tests is such a
  finalizer when the edited work still holds noise; the conformance tests use
  `conformance_runs.CheckingFinalizer`, which notes the fallback as the real Finalizer does.
- If the record format changes (ADR 0012), these checks change with it.
