# 0016. Key point coverage: a second look, single-claim key points, shorter redrafts, and missing key points no longer stop the editing

Status: accepted (2026-12-07)

## Context

The first real run of a whole piece (ADR 0014: Anthropic's default writing model, Cerebras's
default scoring model, a made-up 250-word notice about repainting a village footbridge) ended as
Partial with a poor text. It was 403 words long, its opening had five paragraphs that said the
same thing, eight noise sentences were never removed, and no pass reshuffled anything. Three
weaknesses of the method combined:

1. **A key point was judged one sentence at a time.** The Utility Scorer asks, for each
   sentence on its own, whether it conveys each key point of its section (ME-4, ADR 0010). The
   Planner had written an opening key point that joined two claims ("A few pounds of paint and
   one shared Saturday keep the school path open, and here is how to join in"). The Drafter
   spread it over two sentences, both useful, and neither was credited. A key point the user
   supplied, with two halves joined by "whereas", was credited in one pass and not in another.
2. **The redraft wrote too much.** Each of the two redrafts added two paragraphs to the opening
   that restated it and announced what the piece would cover. Most of those sentences were
   noise, and the key point was still not credited to any one of them.
3. **A missing key point stopped the loop.** With both redrafts spent, the Controller stopped
   at once, as Algorithm 1 and Table 5 say ("then Partial"), before the stability test and
   before any reshuffle. So the text delivered was the draft plus the redrafts, never pruned and
   never ordered, and the final check then failed on its noise.

The specification's Section 8 defines Partial as "a fault stopped the loop early", and
Algorithm 1 reads "redraft them into their sections (Partial after R_max redrafts); continue".

## Decision

1. **A second look before a key point is called missing.** After the sentence-by-sentence
   scoring, for each key point that no signal sentence was credited with, the Utility Scorer
   (`ModelUtilityScorer`) asks the scoring model once more, with the whole section in view: the
   section's heading (for the opening, the title), every body sentence of the section numbered
   from 1, and the key point. Two questions:
   - `conveyed`, yes or no: do these sentences, taken together, convey the key point?
   - `carrier`, a choice: which one sentence carries most of it? The labels offered are the
     numbers of the section's *signal* sentences, and `none`.

   If the answer is yes and a sentence is named, that sentence is credited with the key point
   (the key point is added to its `UtilityScore.key_points`). Any other pair of answers leaves
   the key point missing. So a key point is still conveyed by one named signal sentence (ME-4),
   the record is unchanged in shape, and the conformance checks need no new idea.

   - The named sentence must be a signal sentence of that section. The scoring client refuses a
     label that was not offered (IF-1), and `read_second_look` checks again; either way the
     result is a `ScoringFault` naming the key point, which the Controller retries like any
     other scoring fault.
   - Noise sentences are shown, since the reader of the section would read them, but cannot be
     named: they are due to be cut, so a key point cannot rest on one.
   - No request is made when nothing is missing, and none for a section that has no signal
     sentence. The requests of one measurement go as one batch.
   - The wording is in `modes/prompts/measure.toml` under `[second_look]`, and
     `MeasurePrompts` refuses a file without it. The instructions and the questions are fixed
     wording; the brief, the key point and the section go in the context (IF-6).
   - The request does not carry the text before the section. The question is whether the
     section states the key point, not whether it is new to the reader; newness was already
     judged sentence by sentence.

2. **Key points the Planner writes itself are single claims.** The outline prompt
   (`planner-outline.md`) now says each key point of the Planner's own (the opening's, ADR 0009)
   must be a single claim that one sentence can state, and that two things to say are two key
   points. Key points the user supplied keep their wording, whatever their shape (PL-4): the
   second look is what handles those. This is wording only; nothing checks it by arithmetic.

3. **The redraft writes less.** The redraft prompt (`drafter-redraft.md`) asks for the fewest
   sentences that state the missing key points plainly: one short paragraph, normally one to
   three sentences, with each key point given one sentence that states the whole of it. It must
   not announce what the piece or the section will cover, address the reader about reading on,
   or restate anything the section already says.

4. **Missing key points no longer stop the editing.** When a key point is still missing and no
   redraft is left, the Controller marks the run to end as Partial, with the note it had before,
   and the pass carries on to the stability test and the reshuffle as if nothing were missing.
   The loop then stops for any of its usual reasons (stable, `k_max`, nothing changed, a
   repeat, a fault, a cancel). The outcome stays Partial whatever that reason is, even if a later
   measurement finds the key point after all.
   - **This departs from the letter of the specification**, which says a fault stops the loop
     early. The reason is the run above: stopping early delivered a worse text than carrying
     on would have, and Partial already tells the user the text is not what was planned.
   - A redraft that gives no usable text (the Drafter fails, or its text holds a heading) is
     treated the same way. ADR 0012 (point 7) ended the run at once; now the run is marked
     Partial and the pass goes on, without measuring the same structure again. A later pass may
     try the redraft again while one is left.
   - The loop still always ends. A pass either redrafts (at most `r_max` times in a run) or
     goes on to the checks of Algorithm 1, which make at most `k_max` reshuffles. So the count
     of measurements is still at most `k_max + r_max + 1` (Proposition 1).
   - `RunResult.stop` and `run.json`'s `stop` give why the loop stopped (`stable`, `k_max` and
     so on). `StopReason.KEY_POINTS_MISSING` is no longer given to any run; it is kept so that a
     record written before this change can still be loaded.
   - `run.json` gains `carried_on`: one entry per pass the loop went on from with key points
     missing, `{"pass", "key_points", "why"}`, where `why` is `none_left` or `no_text`. The
     pass record's notes say the same. The report gets one note for the fault (once for each
     different set of missing key points) and then the note for why the loop stopped, so it
     gives both. The record format number is unchanged: the new key is an addition.
   - A pass that carried on has a pair table and operations like any other, so ADR 0012's
     point 6 ("a pass that redrafts, stops, or is abandoned after measuring has no pair table")
     no longer covers a pass whose key points were left missing.

5. **`shannon check` agrees.** The stopping check (LP-1 to LP-3) walks Algorithm 1 with the new
   rule: a pass with missing key points redrafts while a redraft is left; otherwise, or when its
   redraft added nothing, it must be listed in `carried_on` and must go on. A run with any
   such pass must be recorded as Partial. A record that stopped with `key_points_missing`, as
   the Controller did before, fails the check, and the finding says why. The check names this
   ADR in its `basis`. The sequence check (GL-1, DR-1) accepts a key point that was never
   written when the run is Partial and `carried_on` names it. ADR 0015's table of runs that end
   early changes with this: a Partial run with a key point missing, or whose redraft gave no
   text, now reshuffles, so its RS checks apply.

6. **The tuning defaults are unchanged**, and so is the live test's assertion that the outcome
   is Converged or Bounded.

## Consequences

- A measurement costs one more scoring request for each key point that the sentence-by-sentence
  scoring left uncredited, and none when every key point was credited.
- The second look can be wrong in the other direction: a lenient scoring model could say a
  section conveys a key point that it only touches on. The wording asks it to be strict (every
  part of the key point stated), and a credit still needs a named signal sentence.
- A credited sentence may hold only part of its key point. The Restructurer does not consult
  key points when it prunes or moves, so the other sentences that carry the rest are kept or
  cut on their own utility, as before. If they are cut, the next measurement's second look says
  so and the key point is redrafted.
- A run that carries on with a key point missing spends the scoring requests of the passes
  that follow. That is the price of delivering a pruned, ordered text.
- A Partial run's report now holds two notes that must be read together: what was left out,
  and why the loop stopped.
- Older records whose stop was `key_points_missing` still load, and fail the stopping check.
- The live run made after the change (the same made-up brief, the same two models) ended as
  Converged in two passes: one noise sentence removed, one paragraph moved, 205 words, every
  key point credited, and `shannon check` passed all twelve checks on its record. In that run
  the Planner wrote a single-claim opening key point and every key point was credited sentence
  by sentence, so no second look and no redraft was needed; one run does not show how often
  that will hold. The second look was tried on its own against the same scoring model
  (`tests/live/test_second_look_live.py`): it credited a key point whose two halves were in two
  sentences and left an absent one missing.
