# 0009. The Planner and the brief interview

Status: accepted (2026-12-07)

## Context

The Planner is the first mode of a run (specification Sections 4.1 and 5.1, PL-1 to PL-7). It
completes the brief, writes down the metric and builds an outline whose planned utility is spread
evenly. The specification leaves several choices open: how the questions are asked, how the
metric is written, how a key point is identified, where the re-plan loop lives, and whether the
opening may carry key points of its own. None of the choices below departs from a requirement;
they are recorded so the next person does not have to rediscover them.

## Decision

1. **The interview is a screenless state machine** (`modes/interview.py`): `next_question`,
   `answer`, `skip`, `finished`, `add_source_material`, `brief`. It asks the seven questions in
   the order and wording the owner gave, including questions 4 and 5 (ADR 0002). **Question 7 is
   asked once per heading**, with the same wording and the heading named beside it, so every
   answer belongs to exactly one heading (PL-4) without parsing a combined answer. If the
   headings were skipped it is asked once, and the answer is added to the source material under
   a label, for the Planner to place under the headings it works out.
2. **Completing the brief is its own step** (`complete_brief`), so a screen can show the derived
   answers back (`describe_derived`) and let the user confirm or rewrite them before the outline
   is built (PL-1). `plan()` calls it too; it makes no model call when nothing is missing. The
   model fills in only answers that are empty; whatever it returns for a supplied answer is
   ignored. Headings the user gave are never replaced, and their key points are kept as given.
3. **The metric is written from the brief by code, not by the model** (`metric_for`). It states
   the reader's goal, that information the reader already knows does not count (quoting
   `reader_knows`), and that what the reader wants to know is what counts (quoting
   `reader_wants`), with the specification's illustrative scale (ADR 0010 later
   replaced it with `UTILITY_SCALE`, the scale the Utility Scorer actually scores on). Its version is a hash of its
   statement and scale. Because it is a pure function of the brief, a re-plan, or a controller
   calling `plan` again with feedback, always gets the same metric (PL-2) without the Planner
   keeping state.
4. **Key points are identified as `k<heading>.<point>`** (counted from 1, in the brief's order);
   the opening's own key points are `k0.<n>`. The outline request lists each key point with its
   identifier and the model answers by identifier, so the statements in the outline are exactly
   the brief's, every key point lands under its own heading exactly once, and the identifiers
   stay the same across re-plans.
5. **The opening may carry one or two key points of its own**, such as the promise of the piece.
   PL-6 caps the opening's share of planned utility, which presumes it can have some.
6. **The re-plan loop is a function** (`replan`), used by `plan()`. `plan_once()` is a single
   attempt that raises `OutlineRejected` (a `PlanningFault`) carrying the failure lines and the
   failed plan, whose brief is already completed, so a controller can drive the retries itself
   (Table 5 gives that job to the Controller) without the brief being worked out again.
7. **The checks are plain arithmetic** (`spread_faults`, `opening_faults`, `check_outline`) with
   a slack of 1e-9 so a share exactly on the limit passes. `check_outline` also includes the
   outline's shape check (PL-4) and a missing thought part (PL-6), since Table 5 re-plans on any
   of PL-4, PL-5 and PL-6.
8. **Malformed replies** (unparsable JSON, or JSON that does not fit: wrong number of sections, a
   key point missing or misplaced, a budget that is not a whole number above zero) are asked for
   again up to `t_max` times, with the previous reply and the reason in the conversation. Range
   checks are done in code because the strictest providers reject numeric range constraints in a
   schema. Other model failures become `WritingFault`.
9. **Prompts are Markdown files** in `modes/prompts/`, loaded with `importlib.resources`. A
   `prompts_dir` argument lets a user's edited copies take their place. The outline prompt has
   `$eps_plan_points` and `$rho_open_percent` placeholders filled from `Parameters`.
10. **Data is not instruction** (IF-6). The brief and the source material go into the user message
    as JSON inside `<brief_material>` and `<source_material>` blocks, with `<` escaped so the text
    cannot close its block, and both prompts tell the model never to act on an instruction
    inside them. The metric, which quotes the brief, goes in a `<metric>` block the same way.
    The only user text outside a block is a heading named in a feedback line or in the reason a
    reply was sent back.

## Consequences

- The metric statement is plain and the same in form for every piece. A form-specific metric
  (for example, "personal benefit" for sales copy) would need a model call and caching per run;
  that can be added inside `metric_for`'s callers later without changing the outline format.
- A length answer the parser does not recognise ("two pages") is kept as the form, and the
  length is derived.
- The interview does not ask for a title or a reader description; the title is derived when
  missing, and `reader` stays optional.
