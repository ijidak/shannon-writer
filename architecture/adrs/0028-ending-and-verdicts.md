# 0028. The ending of a persuasive run: the conclusion, the verdicts and the revision passes

Status: accepted (2026-12-20)

## Context

Algorithm 4 of the persuasive writing flow specification (`system-design/persuasive-writing/`)
ends a run's drafting. The Writer adds a conclusion, the Reader gives a verdict on the whole
draft, the Writer revises after a *no* up to `N_v` times, and, once Editing and Final draft are
done, the Reader gives a second verdict on the final text that only goes in the report
(EN-1 to EN-7, HO-6, Table 11). The state already holds the rules (ADR 0025) and the two roles
exist (ADR 0024). `shannon_writer.persuasive.ending` is the driver for this one phase. It leaves
several points open that this record settles. `docs/components.md` describes the module.

## Decision

- **The ending stops where `hand_over()` is possible and does not call it.** The hand-over piece
  calls `hand_over`, builds the editing brief and runs the edit loop. `run_ending` returns an
  `EndingResult` that says how it ended (`convincing`, `not_convincing`, `verdict_missing`,
  `cut_short`, `cancelled`). Only `convincing` is a last *yes*, so a draft whose last verdict is
  *no* is never reported as convincing (EN-6).
- **The final verdict is the Reader's own two entries, written after the `handover` entry.**
  `final_verdict(state, reader, text)` calls `Reader.verdict` on the final text, which writes a
  `reader_request` and a `reader_answer`. `replay` already reads a verdict request after the
  hand-over as the final verdict and applies it as nothing, so the state is unchanged (HO-6) and
  a record that holds it replays. Before the hand-over the same two entries would be read as a
  draft verdict, so `final_verdict` raises `ValueError` unless the state is handed over. A Reader
  that fails there is recorded by the Reader's `fault` entry, and the result says the verdict is
  missing (Table 11).
- **A revision pass is begun on the state once the Writer's reply is usable, not before it is
  asked for.** A pass has no entry of its own: `replay` begins one at the first `rewrite` of
  cause `revision`. If the pass were begun first and the Writer then failed, the live state would
  count a pass the record does not show, and replay would disagree.
- **One Writer request per pass, tried on a copy first.** The reply holds the rewrites and the
  reasons the Writer judges no truth can address. The rewrites are applied in order to a copy of
  the state; whatever the state refuses (the title, a part that does not exist, a paragraph with
  a blank line, a conclusion left resting on a truth the body drops, EN-3) is an unusable reply
  and the Writer is asked again with the reason (PI-1, PI-2). Applying them straight to the state
  would leave half a pass applied when the third rewrite is refused, and a retry would apply the
  first two again.
- **A rewrite keeps the segment's heading, and the Writer is not asked for one.** The state
  refuses a rewrite that adds or drops a heading (WL-7). The conclusion is written with no
  heading: a heading of its own would be a section of the work that no part of the outline
  planned, which the hand-over's list of sections would then carry (HO-3).
- **A pass that rewrites nothing is not a pass.** If the Writer names only reasons no truth can
  address, those are recorded as gaps and the ending stops with the last verdict *no*: the draft
  is unchanged, so asking the Reader again would only repeat a question whose answer the Writer
  has already ruled out. A reply with neither a rewrite nor a gap is unusable. The specification
  says the verdict is asked again after a pass; a pass that changes nothing is outside that.
- **Gaps (EN-7) come from two requests.** Each revision pass can name reasons no truth can
  address. After the last *no*, when no pass is left, the Writer is asked once more for the same
  thing, because the loop of Algorithm 4 breaks before its rewrite step and the reasons that
  matter most are the ones of the last *no*. A reason must be one the Reader gave, up to spacing
  and case; it is recorded in the Reader's wording. A reason already recorded is not recorded
  twice. Each `gap` entry refers to the `reader_answer` it came from.
- **Faults follow Table 11.** A Writer that fails at the conclusion, a rewrite or the gaps ends the
  ending `cut_short` and the draft is handed over as it stands (Partial). A Reader that fails at
  a verdict is `verdict_missing` and the run goes on; the last verdict kept is the earlier one, if
  any. Neither writes a second `fault` entry. After a failed conclusion the state stops
  consulting, because `replay` reads a `fault` written before the conclusion as a fault of the
  writing loop and does so; the live state has to be the state replay rebuilds.
- **A state that is not at the end of its writing loop is the caller's mistake.** `run_ending`
  raises `StateError` before any request when a part is still planned, a consultation or pause is
  owed, or the conclusion is written. It finds out by trying a conclusion on a copy, so the
  answer is the state's own.
- **Cancelling** is checked before each request. It ends the ending as `cancelled` with the
  state as the last step left it.

## Consequences

- The record of every case holds the conclusion, each verdict request and answer, and each
  rewrite with the entry it replaces, and `tests/test_persuasive_ending.py` replays each.
- The hand-over piece calls `final_verdict` after `hand_over()` and the edit loop, and owns the
  `handover` entry and the report. It must pass the final text exactly as the edit loop gives it.
- A later introduction writer attaches at `introduction(state)`, which today returns nothing
  (EN-1, Section 6.1).
