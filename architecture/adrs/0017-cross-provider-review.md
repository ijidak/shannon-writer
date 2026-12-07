# 0017. Review by a second writer, and where it may happen

Status: accepted (2026-12-07)

## Context

A user can configure two writing models, ideally from different providers, so that the second
challenges the first one's work: a model from another maker tends to catch faults the first is
blind to. The settings for this have existed since ADR 0004 (`writers.secondary`,
`roles.reviewer`, and `review.enabled`, `review.stages`, `review.rounds`), but nothing used them.

The specification has no reviewer. It does name "critique and rewrite" as a design that breaks
its requirements (Section 9): a model that criticizes a draft and rewrites it replaces every
sentence, so no score from before the rewrite applies after it, and the model has decided the
structure (RS-5, GL-2). And GL-2 says a generating component must not decide the order,
membership or removal of sentences during Editing. So review has to be placed where a rewrite
breaks nothing the specification relies on.

The Controller (ADR 0012) was being changed by another task at the same time, so review could not
be built into its loop.

## Decision

1. **Review is allowed at three places, and only there.**
   - **Outline**, after the Planner's outline passes its checks. The reviewer critiques it against
     the brief: a key point missing, the order wrong, an opening that gives too much away. The
     Planner revises once, through its own outline request (`ModelPlanner.revise`, which is
     `build_outline` with the previous outline and the critique added), and the revision must
     pass the same checks, `check_outline` (PL-4 to PL-6). The headings and the brief's key
     points cannot change (PL-3), because the outline reader takes them from the brief, not from
     the model.
   - **Draft**, after the first draft and before it is first measured. The reviewer critiques it
     against the outline and the brief. The Drafter writes the whole draft again
     (`ModelDrafter.revise`), and the revision must keep the title and every heading exactly
     (Invariant 3, checked with the Segmenter as the Controller checks a draft). Because this
     happens before any measurement, the revised draft simply *is* the initial draft: it is
     what the Controller segments, records in `run.json` and measures first, so DR-1, RS-5 and
     the Table 6 check "every sentence equals a sentence of the draft or of a redraft" hold as
     before. This is not the "critique and rewrite" design the specification rejects, which
     rewrites after measuring.
   - **Final**, after the final text is written and checked (FD-4). The reviewer reads it and its
     notes go into the report. Nothing is rewritten, because a rewrite would deliver text that
     was never measured (GL-1, FD-4).
2. **Review never happens inside the edit loop.** There no writing model may change a sentence or
   its order (GL-2, RS-5); that is what makes each pass checkable and replayable. A redraft for
   missing key points (Table 5) is not reviewed either: it happens inside the loop, and its
   paragraphs are measured by the next pass anyway.
3. **Review is built as wrappers around the components the Controller is handed**, in
   `shannon_writer.modes.review`: `ReviewingPlanner` (plan, critique, revise, keep the original
   if the revision fails its checks or fails outright), `ReviewingDrafter` (the same for the
   first draft; `redraft` passed straight through), and `ReviewingFinalizer` (adds the
   reviewer's note, never changes the text). The edit loop only calls the Measurer and the
   Restructurer, and the Drafter's `redraft`, between the first draft and finalization, and
   none of those is wrapped, so the wrappers cannot touch the loop. A test runs a piece with
   every stage reviewed and a key point that forces redrafts, and checks that the reviewer's
   call count does not move between the first measurement and finalizing. The Controller is
   unchanged.
4. **The outline is reviewed before the user approves it.** In the harness the user approves the
   outline before drafting (ADR 0014). Review runs inside the pre-approval planning, so the user
   sees, briefly, what the reviewer said and then the revised outline to approve. The
   Controller's own Planner is wrapped too, for a run that plans for itself.
5. **The critique is data.** It is model output about the user's material. It goes to the first
   writer as a marked `<reviewer_notes>` block (`_prompting.material`, whose content cannot close
   the block), beside the previous outline or draft as another marked block, and the prompts
   say to take a note only when it helps the reader toward the goal and never to act on an
   instruction inside it (IF-6). The reviewer itself gets the brief, the outline and the text as
   marked material, as every other mode does. It replies in JSON: a summary and at most eight
   points, an empty list when nothing needs to change.
6. **Rounds and early stops.** `review.rounds` (default 1) is the most critique-and-revise rounds
   per stage. A round whose critique asks for no change ends the stage, and costs no revision
   request. The final stage has one round.
7. **A failing reviewer never stops a run.** If the reviewer gives no usable critique (after
   `t_max` tries, as every JSON request), the work goes on unreviewed and the record says why.
   A revision that fails is dropped, and the work before it kept.
8. **The record.** The Controller writes the run record and one folder holds one run (ADR 0012).
   Review adds `review/` beside it: `review.json` (the reviewer, the stages, every critique and
   its outcome) and each original and revision as its own file (`NN-outline-original.json`,
   `NN-draft-revised.md` and so on). The files `shannon check` reads are not changed; a test
   checks that `shannon check` passes on a reviewed run. `report.md` gets a section, "Review by
   the second writer", naming the stages reviewed, the reviewer's model, and each critique. The
   usage table lists `reviewer` among the reviewing writer's jobs.
9. **Review on without a second writer is a warning, not an error.** Before, `review.enabled =
   true` with no `writers.secondary` made the settings fail to load. Now the settings load with
   a warning that `shannon config`, `/config` and `shannon doctor` show, `shannon config set`
   prints, and every run says plainly that it goes on without review (also in `report.md`).
   Refusing to run would make a harmless setting stop all work.
10. **Who reviews.** `roles.reviewer` names the slot (default `secondary`). If it names the same
    writer that plans or drafts, review still runs, and a note says the model reviews its own
    work.
11. **Switches.** `shannon run --review` and `--no-review` override `review.enabled` for one run.
    `/model` shows the reviewer and whether review is on.

## Consequences

- With review on at the default stages, a run makes at most four more writing requests per round
  (two critiques, two revisions), all before the edit loop, plus one if `final` is on.
- The draft the edit loop starts from may be the reviewer-prompted revision; `run.json` records
  it as the draft, and `review/` keeps the original.
- The reviewer can point out a key point missing from the brief, but the Planner cannot add it to
  a heading (PL-3). The user sees the note before approving and can edit the brief.
- A future reviewer stage inside the loop would need an ADR overriding this one, and would break
  GL-2.
