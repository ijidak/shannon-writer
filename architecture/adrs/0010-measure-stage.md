# 0010. The measure stage: the utility scale, anchors, and how the scorers ask

Status: accepted (2026-12-07)

## Context

Stage 1 of the edit loop (specification Section 5.3, Algorithm 2, ME-1 to ME-7) gives every
sentence a utility score and every paragraph a disjointedness score. Both come from the scoring
model (ADR 0006), an ordinary language model asked for typed answers. The specification leaves
the scale, the wording and several details to the implementation. This records what
`shannon_writer/modes/measure.py` chose, and the two places where it reads the specification
more narrowly than its words.

## Decision

**1. Utility is a gain from 0 to 4, less 1 for the reader's attention.** One request per body
sentence asks for the *gain*, a rating with a one-line description of each step:

| Gain | Utility | Description |
|---|---|---|
| 0 | -1 | nothing new toward the reader's goal (off the subject, a repeat, or already known) |
| 1 | 0 | almost nothing new: a vague, generic or filler remark |
| 2 | 1 | sets up or supports a point toward the goal |
| 3 | 2 | one new fact, step or reason toward the goal |
| 4 | 3 | a major new point, such as a key point of the section |

Utility = gain - 1 (Section 2.2, `u = g - c` with `c = 1`). The top four rows are the
specification's illustrative scale (-1, 1, 2, 3); the extra step at 0 gives the model a place for
"a little, but not worth reading", which is noise.

**2. The utility scale is the scorer's, and the metric should record it.** The specification
says the Utility response is a "score on the metric's scale", and `UtilityScore.problems(metric)`
can check that. But the Planner writes the metric, and the illustrative scale has no 0, so a
gain of 1 would fail that check. The Measurer therefore checks every utility against its own
scale, `UTILITY_VALUES` (-1 to 3), and `utility_scale()` returns that scale as `ScalePoint`s.
**The Planner should record `utility_scale()` as the metric's scale**, so the metric in the run
record is the scale the scores were given on. The metric's *statement* is what goes to the
model, in every utility request.

**3. The score decides signal or noise; the reason is asked for anyway.** The same request asks
for the reason the sentence would be noise (`irrelevant`, `repeats` or `known`, ADR 0002), which
earlier sentence it repeats (a choice among the numbers of the earlier body sentences, or
`none`), and one yes/no per key point of the sentence's section. Utility above zero is signal and
the reason answer is ignored; at zero or below the reason answer is used. So a reason can never
contradict its score (ME-3, IF-1), and one request per sentence is enough.

- `repeats` with `none` (or the first body sentence, which is not asked the repeat question)
  becomes `irrelevant`.
- Key points are recorded for signal sentences only. ME-4 asks for them only there, and
  `missing_key_points` ignores noise anyway.
- Only body sentences are numbered and offered as repeat targets. Titles and headings are shown
  in the text, marked with `#`, but a sentence that merely restates a heading is not a repeat of
  another sentence that the reorder step could protect (RS-2).

**4. Titles and headings are scored without a request.** Algorithm 2 scores every sentence, and
`Measurement.of` needs every sentence scored. But anchors are fixed by the outline: the
Restructurer never moves, prunes, divides or merges them (RS-5), and every statistic of Section
4.5 counts only body sentences. Their score changes nothing, so the Utility Scorer gives each
anchor `ANCHOR_SCORE`, utility 1 ("sets up a goal-relevant point"), reason signal, no key points,
without asking the model. The worked example in the tests does the same. This is a reading of
ME-2 ("every sentence must receive a utility score") that saves one request per anchor and per
pass; the score is fixed rather than conditional on the text before it.

**5. Disjointedness is a rating from 0 to 4, divided by 4.** Steps: 0 the reader fully expected
it, 1 mostly expected, 2 partly expected, 3 barely expected, 4 nothing prepared the reader for
it. The request holds the form, the reader's goal, the title, the first paragraph and the second
(the c0 of Section 4.4, plus the two windows), and nothing about position, so equal pairs are
equal requests and the scoring model's cache answers repeats (ME-6, IF-3). Two cases are fixed
without a request: the title gets 1 (ME-5), and a second paragraph whose words are the first's
word for word gets 0 (ME-6). "Word for word" compares the words, ignoring spacing and line
breaks only.

**6. The title is the work's title.** The brief's `title` is optional and may be a working title.
The Measurer gives the Disjointedness Scorer a copy of the brief whose title is the title
paragraph of the structure. The measurement and the pair table then send identical requests for
the same link, and the cache answers the second.

**7. Requests go as batches.** All sentence requests of one measurement go as one `ask_many`
batch: each depends only on the text before its sentence, which a measurement never changes
(IF-2). The paragraph links go as a second batch, and the pair table as one batch of its own.
Distinct pairs are asked once per batch.

**8. The brief and the text stay in the context.** The instructions and the question texts are
fixed wording. Everything from the brief, the outline and the work (key point statements
included, numbered so a question can refer to "key point 2") is in the context, which the
scoring client wraps and tells the model never to follow (IF-6). Every word is in
`modes/prompts/measure.toml`, so it can be tuned without touching code; changing a word changes
the cache key.

**9. Faults.** A request that fails, or whose answer fails a check, raises `ScoringFault` naming
the sentence or pair. The Measurer checks every score from whatever scorer it was given before
using it (GL-3, IF-1): a utility on the scale, a reason that agrees with its sign, a repeated
sentence that precedes, key points that exist, a disjointedness in [0, 1].

## Consequences

- The Planner (`modes/planner.py`, built separately) should use `utility_scale()` from
  `shannon_writer.modes.measure` for `Metric.scale`. As merged, `metric_for` uses
  `ILLUSTRATIVE_SCALE`. That still works with the Measurer, which never checks against the
  metric's scale, but a checker that calls `UtilityScore.problems(metric)` would reject every
  utility of 0. Switching `metric_for` is a one-line follow-up, left out of this change to keep it
  to its task.
- A run record shows every title and heading with utility 1 and reason signal. These were not
  judged by a model.
- The live test (`tests/live/test_measure_live.py`) measures a made-up sample with planted
  irrelevant, repeated and already-known sentences against each provider whose key is set.
