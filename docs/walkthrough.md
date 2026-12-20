# Walk-through: one real run, traced through the code

This page follows one real run from the brief to the final text, and says at each step which
code did the work and which numbers it produced. Read it with
[`architecture/Architecture.md`](../architecture/Architecture.md), which describes the same flow
in general terms.

The run is a 300-word how-to, "How to season a cast-iron pan". Claude Sonnet 5.5 (Anthropic)
wrote it and `gpt-oss-120b` (Cerebras) scored it, on 2026-12-07. Its record is kept in the repo
at [`tests/fixtures/reorder-margin-run/`](../tests/fixtures/reorder-margin-run/), so every number
below can be checked:

```bash
uv run shannon check tests/fixtures/reorder-margin-run     # 12 checks, all pass
```

Two things to know before you start:

- **The run predates the reorder margin.** Its second pass reordered a section for a gain of
  0.1, which put a step out of order in the final text. That is the run that led to the
  `eps_r` setting ([ADR 0019](../architecture/adrs/0019-markdown-emphasis-and-reorder-margin.md)).
  It is kept because it exercises pruning, a split and a reorder in three short passes.
  [What today's code does differently](#what-todays-code-does-differently) shows the change.
- **The text is invented.** Nothing in the brief or the record is private.

## The run at a glance

| Step | What happened | Code |
|---|---|---|
| Brief | Read from `brief.toml`; nothing was missing | `core/brief.py` |
| Planning | One request: an outline of 4 sections and 6 key points | `modes/planner.py` |
| Drafting | One request: a draft of 10 paragraphs and 25 sentences | `modes/drafter.py`, `core/segmenter.py` |
| Pass 1 | Measured. 5 noise sentences removed, 1 paragraph divided | `modes/measure.py`, `core/restructurer.py` |
| Pass 2 | Measured. 1 paragraph moved | the same |
| Pass 3 | Measured. Stable relative to pass 2, so the loop stopped | `core/controller.py` |
| Finalizing | Two requests: stitch, then humanize. One final measurement | `modes/finalize.py` |
| Outcome | Converged | `core/controller.py`, `runner/report.py` |

`run.json` records the states the Controller entered, in order: Planning, Drafting, Measuring,
Reshuffling, Measuring, Reshuffling, Measuring, Finalizing, Delivered.

The writing model made 4 requests (8,882 input tokens, 2,776 output). The scoring model made 93
requests and answered 61 more from its cache (140,910 input tokens, 93,938 output).

## 1. The brief

The run was started with `shannon run --brief brief.toml --yes`. `tui/run_command.py` opens a
`Session` without a screen and sends it `/run`, so the path from here on is the same one the
interactive harness takes (`tui/writing.py`).

The brief (`brief.json` in the record) gave every answer:

| Field | Value |
|---|---|
| Form | short how-to article for a cooking blog |
| Target length | 300 words |
| Overall thought | Seasoning is a thin layer of baked-on oil, and three simple steps build one that lasts. |
| Reader's goal | Be able to season a new cast-iron pan correctly the first time. |
| Reader already knows | What a cast-iron pan is, and that people say it must be seasoned. |
| Reader wants to know | What seasoning actually is, exactly what to do, and how to tell it worked. |
| Headings | "What seasoning is", "The three steps", "How to tell it worked", with 5 key points between them |

Because nothing was missing, `ModelPlanner.complete_brief` made no request (PL-1). The
`derived` list in `brief.json` is empty.

## 2. Planning

`ModelPlanner.plan` (`modes/planner.py`) made one request and returned the outline in
`outline.json`:

| Section | Heading | Key points (weight) | Length budget |
|---|---|---|---|
| 0, the opening | the title | k0.1 "Three simple steps will give your new cast-iron pan a seasoning that lasts." (1) | 30 words |
| 1 | What seasoning is | k1.1 (3) | 55 |
| 2 | The three steps | k2.1 (2), k2.2 (3), k2.3 (4) | 160 |
| 3 | How to tell it worked | k3.1 (3) | 55 |

Three things here are done by code, not by the model:

- **The headings and the user's key points are copied from the brief** (PL-3, PL-4). The model
  supplied the part of the overall thought each section establishes, the opening's key point,
  each key point's weight, and the length budgets.
- **The metric is built from the brief** by `metric_for`. It states what counts as progress for
  this reader and fixes the utility scale, from -1 to 3 (`UTILITY_SCALE` in `core/outline.py`).
  Every later sentence score is on that scale.
- **The outline is checked** by `check_outline`. Each section's share of the planned utility
  must be within `eps_plan` (0.10) of its share of the length (PL-5), and the opening may hold
  at most `rho_open` (0.20) of the utility (PL-6). Here section 2 carries 9 of 16 weight points
  (0.56) for 160 of 300 words (0.53), and the opening carries 1 of 16 (0.06).

The outline was approved by `--yes`. The harness then handed the plan to the Controller, which
is why `run.json` lists the planning attempt's source as `given` and the report counts no plan
calls.

## 3. Drafting and segmenting

`Controller.run` (`core/controller.py`) took the brief and the plan. Its `_draft` step called
`ModelDrafter.draft` (`modes/drafter.py`), one request that streamed the whole piece as Markdown.
The draft is the `text` under `drafting` in `run.json`.

`MarkdownSegmenter.segment` (`core/segmenter.py`) then turned the text into a `Structure`: 10
paragraphs (`p0` to `p9`) and 25 sentences (`s1` to `s25`).

- `p0` is the title, and `p2`, `p4` and `p8` are the three headings. Each is one sentence.
- `p1`, `p3`, `p5`, `p6`, `p7` and `p9` are the six body paragraphs, with 21 sentences.

The Controller checked that every heading of the outline was present and in order (Invariant 3).
From this point no component may write a new sentence except a redraft of a missing key point
(RS-5), and this run needed none.

## 4. Pass 1: measuring

`ModelMeasurer.measure` (`modes/measure.py`) scored the structure. The record is
`passes/pass-001.json`.

**Sentences.** `ModelUtilityScorer` sent one request per body sentence, 21 in all. Each request
shows the scoring model the reader, the goal, the metric, the section's key points, the text of
the work before the sentence, and the sentence. It asks for a gain from 0 to 4, the reason the
sentence would be noise, which earlier sentence it repeats, and whether it conveys each key
point. The utility is the gain minus 1. The title and headings get a utility of 1 without a
request.

| Sentence | Text | Utility | Verdict |
|---|---|---|---|
| s2 | Your new cast-iron pan is ready to cook on, but it isn't ready to cook well. | 1 | signal |
| s3 | Three simple steps will give it a seasoning that lasts, and none of them needs special kit. | 3 | signal, conveys k0.1 |
| s4 | You only need soap, a little oil and your oven. | 2 | signal |
| s6 | Seasoning is oil baked onto the iron until it hardens into a slick coating. | 3 | signal, conveys k1.1 |
| **s7** | It isn't a flavour or a spice. | **0** | **noise: irrelevant** |
| s8 | It is a thin, tough layer, and it is what keeps food from sticking and the iron from rusting. | 2 | signal |
| s10 | First, wash the new pan once with soap and dry it fully on a warm burner. | 3 | signal, conveys k2.1 |
| **s11** | This is the only time soap is part of the plan. | **-1** | **noise: repeats s10** |
| s12 | Any damp left on the iron will spoil the layer you are about to build. | 2 | signal |
| s13 | Second, rub in a very thin coat of a neutral oil, such as rapeseed. | 2 | signal |
| s14 | Then wipe off as much as you can, until the pan looks almost dry. | 2 | signal, conveys k2.2 |
| **s15** | Too much oil turns sticky rather than slick, so err on the side of less. | **-1** | **noise: repeats s13** |
| s16 | Third, bake the pan upside down at 230 C for one hour. | 3 | signal, conveys k2.3 |
| s17 | Upside down means any extra oil drains off instead of pooling. | 2 | signal |
| s18 | Turn the oven off and let the pan cool inside it. | 2 | signal |
| s19 | Then repeat the oiling and baking three times for a new pan. | 3 | signal, conveys k2.3 |
| s20 | Each round adds another thin layer, and thin layers are what make the finish last. | 2 | signal |
| **s22** | Look at the pan first. | **0** | **noise: irrelevant** |
| s23 | A seasoned pan is dark and semi-gloss, not dull or patchy. | 2 | signal |
| s24 | Then try an egg: if it slides across the surface, the seasoning is in place. | 2 | signal, conveys k3.1 |
| **s25** | After each use, wipe the pan, dry it on the heat and rub in a drop of oil to keep it that way. | **-1** | **noise: irrelevant** |

A sentence with a utility of zero or less is noise. Every key point was credited
to at least one signal sentence, so `missing_key_points` is empty and the second look at a key
point ([ADR 0016](../architecture/adrs/0016-key-point-coverage.md)) made no request.

**Paragraphs.** `ModelDisjointednessScorer` scored each paragraph against the one before it, 9
requests. The answer is a rating from 0 to 10, divided by 10: 0 means the earlier paragraph
fully prepared the reader for this one, and 1 means nothing did. The title's disjointedness is 1
by definition (ME-5).

| Paragraph | p0 | p1 | p2 | p3 | p4 | p5 | p6 | p7 | p8 | p9 |
|---|---|---|---|---|---|---|---|---|---|---|
| Disjointedness | 1.0 | 0.5 | 0.2 | 0.1 | 0.6 | 0.2 | 0.1 | 0.3 | 0.6 | 0.0 |

**The statistics.** `Measurement.of` (`core/measurement.py`) then worked out the rest with
arithmetic alone:

| Statistic | How it is computed | Pass 1 |
|---|---|---|
| Paragraph signal | The sum of a body paragraph's utilities above zero | p1 6, p3 5, p5 5, p6 4, p7 12, p9 4 |
| Total signal | The sum of paragraph signals | 36 |
| Mean disjointedness | The total, 3.6, over 10 paragraphs | 0.36 |
| Signal smoothness | The standard deviation of paragraph signal over its mean (2.77 over 6) | 0.46 |
| Noise sentences | Body sentences at zero or below | 5 |
| Signal band | `theta_lo` (0.5) and `theta_hi` (2) times the median paragraph signal, 5 | 2.5 to 10 |

`p7`, at 12, is above the signal band. `p9`, at 0.0, is below the preferred disjointedness band
of 0.1 to 0.7; that band is reported in `report.md` and drives no operation. The measurement
also holds the cumulative utility and the windowed signal (windows of 3 and 9 sentences).

## 5. Pass 1: reshuffling

The Controller's loop is `_Run._edit`. On the first pass there is nothing to compare with, so
it went straight to the reshuffle.

**The pair table.** The reorder step needs the disjointedness of every link it might create, not
only the links of the current order. `ModelMeasurer.pair_table` asked for them: for each section,
the link from its heading to each of its paragraphs, every ordered pair of its paragraphs, and
the link from each to the next heading. That is 17 pairs in this pass. Nine were the links of the
current order, already asked for by the measurement, so the cache answered those.

**The four steps.** `reshuffle_in_detail` (`core/restructurer.py`) is arithmetic on the scores.
It calls no model and changes no sentence. It runs four steps in a fixed order (RS-6):

1. **Reorder** (RS-1). Only section 2 has more than one body paragraph. The cost of an order is
   the sum of its links, from the heading through the paragraphs to the next heading. The
   current order `p5, p6, p7` costs 0.2 + 0.1 + 0.3 + 0.6 = 1.2. The other five orders cost
   between 1.9 and 2.4, so nothing moved.
2. **Prune** (RS-2). The five noise sentences were removed: `s7`, `s11`, `s15`, `s22`, `s25`.
3. **Split** (RS-3). After pruning, `p7` still had a signal of 12, above the high threshold of
   10. Its sentences score 3, 2, 2, 3, 2. The most balanced cut is after `s17`, giving parts of
   5 and 7, and both reach the low threshold of 2.5. `p7` became `p7.1` and `p7.2`.
4. **Merge** (RS-4). No paragraph was below 2.5, so nothing was joined.

Each change is an `Operation` in the pass record, with the scores that justified it. The split,
for example, is recorded as:

```json
{"kind": "split", "ids": ["p7", "s17"], "created": ["p7.1", "p7.2"],
 "scores": {"signal": 12.0, "first_signal": 5.0, "second_signal": 7.0, "tau_lo": 2.5, "tau_hi": 10.0}}
```

The new structure differed from the old one and had not been seen before, so the Controller
stripped its scores (`without_scores`) and went round again.

## 6. Pass 2

**Measuring again.** The structure now had 11 paragraphs and 16 body sentences
(`passes/pass-002.json`).

The scoring model's answer cache (`models/scoring.py`) is keyed by the whole request. A sentence
whose request was unchanged, such as `s2` to `s6`, was answered from the cache. A sentence that
came after a removed one had different text before it, so its request was new and it was scored
afresh. A pair of paragraphs was rescored when the text of either had changed: the link from the
heading `p4` to `p5` went from 0.2 to 0.4 once `s11` was gone from `p5`.

| Statistic | Pass 1 | Pass 2 |
|---|---|---|
| Total signal | 36 | 34 |
| Mean disjointedness | 0.36 | 0.39 |
| Signal smoothness | 0.46 | 0.13 |
| Noise sentences | 5 | 0 |
| Paragraphs outside the signal band | p7 | none |

**The stability test.** `is_stable` (`core/controller.py`) is Equation 4 of the specification:
mean disjointedness may have moved by at most `eps_d` (0.02), signal smoothness by at most
`eps_gamma` (0.05), and at most `nu_max` (0) noise sentences may remain. Mean disjointedness had
moved by 0.03 and smoothness by 0.33, so the work was not stable and the loop reshuffled again.

**Reshuffling again.** The pair table now held 25 pairs, because section 2 had four paragraphs.

1. **Reorder.** The current order `p5, p6, p7.1, p7.2` cost 0.4 + 0.3 + 0.2 + 0.3 + 0.6 = 1.8.
   The order `p5, p6, p7.2, p7.1` cost 0.4 + 0.3 + 0.4 + 0.3 + 0.3 = 1.7. The run's rule was the
   specification's, "adopt any order that costs less", so `p7.2` moved ahead of `p7.1`.
2. **Prune, split, merge.** Nothing to do.

The saving came from the last link: the scoring model rated the step from the "bake the pan
upside down" paragraph to the "How to tell it worked" heading at 0.3, and the step from the
"repeat three times" paragraph to that heading at 0.6. In the text, though, the move put "Turn the oven off and let the pan cool" one
paragraph before "Third, bake the pan upside down at 230 C for one hour."

## 7. Pass 3: the loop stops

The third measurement (`passes/pass-003.json`) gave a mean disjointedness of 0.38 and a signal
smoothness of 0.11, with no noise. Against pass 2 that is a move of 0.01 and 0.02, inside both
limits, so `is_stable` was true. The Controller stopped the loop without reshuffling, with the
reason `stable`:

```json
"outcome": "converged",
"stop": {"reason": "stable", "pass": 3, "compared_with": 2}
```

The other ways a loop can end are in `StopReason`: a reshuffle that changes nothing, `k_max`
reshuffles reached, a structure seen before, or a fault.

## 8. Finalizing

The Controller handed the structure of pass 3 to the `Finalizer` (`modes/finalize.py`), which
made two requests to the writing model:

1. **`ModelStitcher.stitch`** repairs the seams the edits left. It may add connecting words; it
   may not add a claim, drop one, or change the order (FD-1, FD-2).
2. **`ModelHumanizer.humanize`** removes phrasing that marks text as machine-written (FD-3).

Both return one text per body paragraph, keyed by paragraph identifier, and the Markdown is put
together in code with the title and headings copied from the structure. So neither can add,
drop, merge or reorder a paragraph.

In this run the visible edits are two connecting phrases. "Turn the oven off and let the pan
cool inside it" became "After the hour, turn the oven off...", which smooths
over the reorder of pass 2, and "Then try an egg" became "To test it, try an egg".

**The final check** (`final_check`, FD-4) segments the final text and measures it once:

| Condition | Edited work | Final text | Result |
|---|---|---|---|
| Same paragraphs, title and headings | 11 | 11 | pass |
| Total signal at least `1 - eps_f` (0.95) times the edited work's | 35 | 36 | pass |
| Mean disjointedness at most `eps_f` (0.05) above the edited work's | 0.38 | 0.41 | pass |
| Noise sentences at most `nu_max` | 0 | 0 | pass |

It passed first time, so the humanized text was delivered. `final.json` records `"delivered":
"final"`. Had every attempt failed, the stitched text would have been delivered and the notes
would say so.

## 9. The record, the report and the check

The Controller writes the record as it goes, one folder per run:

| File | Holds |
|---|---|
| `run.json` | The journal: states entered, the draft, why the loop stopped, the outcome |
| `brief.json`, `outline.json`, `parameters.json` | The inputs, including the tuning values in force |
| `passes/pass-001.json` and so on | Each pass: the scored structure, the pair table, the operations, the notes |
| `final.json` | The final text and its one measurement |
| `report.json` | The same report as data, with the counts of requests and tokens |

`runner/report.py` renders `report.md` for a person from the same data: the outcome, the final
scores, the paragraphs outside the preferred bands, what each pass did, and a bar chart of
signal per paragraph before and after.

`shannon check` (`core/conformance.py`) reads only the record. It replays each pass through the
Restructurer and confirms the recorded structure comes out (GL-2), recomputes the thresholds and
the stopping condition, and checks that every sentence of every structure is a sentence of the
draft, unchanged (RS-5). All 12 checks pass on this record.

## What this run shows about the method's limits

The run converged and conforms, and the final text is clean apart from one step out of order.
Three things in the record are worth knowing, because conformance does not catch them:

- **A reorder on a difference too small to mean anything.** The move in pass 2 saved 0.1 on a
  scale whose steps are 0.1. In live tests the same link has scored 0.1 to 0.3 apart between
  two runs or two models (ADR 0019). This is what the reorder margin now prevents.
- **A lenient key-point credit.** The key point k2.2 is "Rub in a very thin coat of oil and wipe
  off the excess, because too much turns sticky". The sentence carrying the reason, `s15`, was
  scored as a repeat of `s13` and pruned. The key point stayed credited to `s14`, which has the
  wiping but not the reason, so the final text never says why to wipe the oil off.
- **Scores drift between passes.** A sentence rescored with different text before it can get a
  different answer. `s16` scored 3, then 2, then 3. The credit for k3.1 moved from `s24` to
  `s23`. The cache keeps one request consistent within a run; it cannot make two different
  requests agree.

## What today's code does differently

With the default `eps_r` of 0.3, the reorder step adopts a new order only when the cost falls by
more than 0.3. Replaying pass 2 of this record with today's defaults gives no operation and this
note:

```text
Section 2: kept its order; reordering to p5, p6, p7.2, p7.1 would lower its cost only from
1.8 to 1.7, by 0.1, not more than the reorder margin eps_r = 0.3.
```

A reshuffle that changes nothing ends the loop, so the run would have stopped at pass 2 with the
reason `unchanged`, still Converged, with the steps in their drafted order. The record itself
has no `eps_r`, because it was made before the setting existed, so `shannon check` reads it with
a margin of 0 and it still conforms.

## Try it yourself

```python
from shannon_writer.core.controller import RunRecord, is_stable
from shannon_writer.core.parameters import Parameters
from shannon_writer.core.restructurer import reshuffle_in_detail

record = RunRecord.load("tests/fixtures/reorder-margin-run")

first, second, third = record.passes
print([op.kind.value for op in first.operations])       # five removes and a split
print(second.pair_table.cost(["p4", "p5", "p6", "p7.1", "p7.2", "p8"]))    # 1.8
print(is_stable(second.measurement, third.measurement, record.parameters))  # True

# Pass 2 again, with today's default reorder margin: the order is kept.
again = reshuffle_in_detail(
    second.measurement.structure, second.measurement, second.pair_table, Parameters()
)
print(again.operations, again.notes)
```

`tests/test_docs_walkthrough.py` checks the numbers on this page against the record.
