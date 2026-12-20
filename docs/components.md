# How the components work

The parts of the program, one by one: what each does, what it asks the models, how it checks the
answers, and how to call it from Python. You do not need any of this to use the program. It is
here for people who want to change a prompt, tune a setting knowingly, or build on the code.
[`architecture/Architecture.md`](../architecture/Architecture.md) shows how the parts fit together,
and each part has an architecture decision record (ADR) in [`architecture/adrs/`](../architecture/adrs/).

## The Restructurer, from Python

Stage 2 of the edit loop is a library function that the Controller calls in every pass; you can also call it yourself. Given a measured structure, its measurement and the pair table, it reorders each section's paragraphs to the cheapest order (when that lowers the section's cost by more than `eps_r`, ADR 0019), removes noise sentences, divides overloaded paragraphs and joins thin ones, and returns the new structure and the operations it applied. It calls no model and never changes a sentence's text.

```python
from shannon_writer.core import Measurement, Parameters
from shannon_writer.core.restructurer import reshuffle, reshuffle_in_detail

measurement = Measurement.of(structure, outline, Parameters())
new_structure, operations = reshuffle(structure, measurement, pair_table, Parameters())
for operation in operations:
    print(operation.kind, operation.ids, operation.scores)

# The same, plus one note per thing it declined to do and the thresholds it used:
result = reshuffle_in_detail(structure, measurement, pair_table, Parameters())
print(result.notes, result.signal_band)
```

`tests/test_core_restructurer.py` runs it on the specification's worked example (Section 9.2). ADR 0008 records the choices the specification left open.

A structure can have its last paragraph fixed in place: `structure.with_last_paragraph_fixed()`. The Restructurer then orders the other paragraphs of that section before it, never divides it and never merges it with a neighbour, but still removes noise sentences from it. The mark is part of the structure, so the call above does not change. Nothing fixes a paragraph in a run today; it is for the persuasive writing flow, whose draft ends with a conclusion ([ADR 0023](../architecture/adrs/0023-fixed-last-paragraph-and-no-headings.md)).

## The Controller, from Python

The Controller runs one piece from brief to final text: plan, draft, then measure and reshuffle until the work is stable, then the final draft. The harness and `shannon run` build the real components from the settings (`shannon_writer.runner.build_components`) and hand them to it; you can also use it as a library class with components of your own. It calls no model itself. You give it the components, and it decides what to call next, checks every answer, stops when the specification says to, and writes down everything that happened.

```python
from shannon_writer.core import Parameters
from shannon_writer.core.controller import Controller, RunRecord

controller = Controller(
    planner=planner,        # the interfaces of shannon_writer.core.interfaces
    drafter=drafter,
    measurer=measurer,
    finalizer=finalizer,    # shannon_writer.modes.finalize.Finalizer, or any function of its shape
    parameters=Parameters(),
    # segmenter= and restructurer= default to the real ones
    # outline_check=check_outline  (shannon_writer.modes.planner) to check the outline here too
    # scoring_retries=0            when the measurer retries each request itself (ModelMeasurer does)
    # usage=scoring_model.usage    to add request and token totals to the report
)
result = controller.run(
    brief,
    "path/to/record-folder",          # must not already hold a run
    progress=lambda event: print(event.message),   # state changes, one line per pass, the outcome
    should_cancel=cancel_event.is_set,              # asked between steps
    # plan=approved_plan, draft=text  to start from a plan or a draft made beforehand
    # fix_last_paragraph=True         to keep the draft's last paragraph last (ADR 0023)
)
print(result.outcome)   # converged, bounded, partial or rejected
print(result.text)      # the final text; None when rejected
print(result.report.notes, result.report.counts)

record = RunRecord.load("path/to/record-folder")   # everything the run wrote, loaded back
```

What the four outcomes mean:

| Outcome | Meaning |
|---|---|
| Converged | The measurements stopped moving and no noise was left, or a reshuffle found nothing to change |
| Bounded | The loop stopped at `k_max` reshuffles, or a reshuffle went back to an earlier structure (the best one seen is delivered) |
| Partial | A fault stopped the loop early (a scorer that kept failing, a reshuffle that failed), a key point was still missing when no redraft was left, the final draft could not be written, or the run was cancelled. A text is still delivered, built from the last structure that was measured |
| Rejected | No text: the brief lacks the overall thought or the reader's goal, the outline or the draft kept failing its checks, or nothing could be measured |

A key point that is still missing after `r_max` redrafts (or whose redraft gave no text) does not stop the editing. The run is marked to end as Partial, and the loop carries on to the stability test and the reshuffle as if nothing were missing, so the text delivered is still pruned and put in order. The loop then stops for any of its usual reasons (`RunResult.stop` is `stable`, `k_max` and so on), the outcome stays Partial, and the report gives both notes: the key points left out, then why the loop stopped. `run.json` lists each such pass under `carried_on`. ADR [0016](../architecture/adrs/0016-key-point-coverage.md) records why: the first real run spent both redrafts on one key point and then stopped with eight noise sentences still in the text.

The record folder holds only JSON: `run.json` (the journal of the run), `brief.json`, `parameters.json`, `outline.json`, `passes/pass-001.json` and so on (one per measurement: the structure before, every score and statistic, the pair table, the operations applied), `final.json` (the final text and its measurement) and `report.json`. The same components giving the same answers write the same bytes. A cancelled run leaves a complete record and, if anything was measured, the edited text as it stood.

With `fix_last_paragraph=True` the last paragraph of the draft stays the last paragraph of the work: the edit loop never moves it, divides it or merges it, though it may remove noise sentences from it, and a redraft for its section goes in before it. `run.json` names the paragraph under `fixed_paragraph`, and `shannon check` adds a check that it stayed last. The draft may have no heading at all: it is then one section under the title. Left out, the option changes nothing, and the record is the same byte for byte. `tests/test_fixed_last_paragraph.py` covers both ([ADR 0023](../architecture/adrs/0023-fixed-last-paragraph-and-no-headings.md)).

`tests/test_core_controller.py` runs the specification's worked example to Converged after one reshuffle, and reaches each outcome and each fault of the specification's Table 5 with the scripted components in `tests/controller_fakes.py`. ADR 0012 records the choices the specification left open.

## Planning: the brief interview and the Planner

Before anything is drafted, the program finds out what the piece is for and who reads it, then
plans an outline that spreads the useful points evenly from start to finish. That is what stops a
piece from giving its whole story away in the first paragraph. The code is in
`shannon_writer/modes/interview.py` and `shannon_writer/modes/planner.py`.

### The interview

`BriefInterview` asks seven questions, one at a time, in this order:

1. What kind of piece is this, and about how long should it be?
2. What overall thought should the piece convey?
3. What is the reader's goal in reading it?
4. What does the reader already know?
5. What does the reader want to know as they read?
6. What are the main headings?
7. What key points must be covered under each heading?

Question 7 is asked once for each heading. Any question can be skipped (an empty answer skips
it), and source material can be pasted at any time. The interview has no screen of its own, so
the terminal screen and a script drive it the same way:

```python
from shannon_writer.modes.interview import BriefInterview

interview = BriefInterview()
while not interview.finished:
    question = interview.next_question()     # .text, .number, .heading (question 7)
    interview.answer(input(question.display + "\n> "))   # "" skips
interview.add_source_material(open("notes.txt").read())
brief = interview.brief                      # a Brief; everything in it is marked supplied
```

"An advertorial, about 400 words" becomes `form = "An advertorial"`, `target_length = 400`.
Headings and key points are one per line; bullets and numbering are removed.

### The Planner

```python
from shannon_writer.modes.planner import ModelPlanner, describe_derived
from shannon_writer.core import Parameters

planner = ModelPlanner(writer, Parameters())        # writer from build_writer(...)
completed = planner.complete_brief(brief)           # fills in what was skipped
for line in describe_derived(completed):            # show it back for confirmation
    print(line)                                     # "Overall thought (derived): ..."
plan = planner.plan(completed)                      # Plan(brief, outline); raises PlanningFault
```

- **Completing the brief.** Whatever the user did not supply (kind, length, overall thought,
  reader's goal, what the reader knows and wants, the title, headings, key points) is worked out
  by the writing model from the rest of the brief and the source material, and marked derived.
  The user's own answers are never changed. If the overall thought or the reader's goal still
  cannot be worked out, `PlanningFault` names it (`fault.missing`), and the run ends Rejected.
- **The metric** (`metric_for(brief)`) says what counts as progress toward the reader's goal:
  information new to this reader; what the reader wants to know counts, what they already know
  does not. It is built from the brief with no model call, so it never changes during a run, and
  its version is a hash of its text.
- **The outline** has the opening (anchored by the title) and then one entry per heading, with
  the user's heading wording and order untouched. Each entry has the part of the overall thought
  it establishes, its key points in order (each prepared by the ones before), each with a weight
  above zero, and a length budget in words. Key points are named `k<heading>.<point>`, such as
  `k2.1`; the opening's own are `k0.1`, `k0.2`. The user's key points keep their wording,
  whatever their shape. A key point the Planner writes itself (the opening's) must be a single
  claim that one sentence can state, because the Measurer credits a key point to one sentence
  (ADR 0016).
- **Two arithmetic checks.** Even spread (`spread_faults`, PL-5): each section's share of the
  total weight must be within `eps_plan` (default 0.10) of its share of the total length.
  Budgets of 300, 500 and 400 words with weights 6, 10 and 8 pass; weights 14, 6 and 4 fail,
  because the first section holds 58% of the weight in 25% of the length. Opening cap
  (`opening_faults`, PL-6): the title and opening hold at most `rho_open` (default 0.20) of the
  weight. `check_outline` runs both plus the outline's shape check.
- **Re-planning.** `plan()` re-plans up to `r_max` times (default 2), telling the model which
  section failed, then raises `OutlineRejected` (a `PlanningFault`) naming it. `plan_once()` is a
  single attempt, for a controller that runs the retries itself; `replan()` is the loop.
- **Malformed replies.** Every request asks for JSON. A reply that does not parse or does not fit
  (a missing key point, a wrong number of sections) is asked for again, saying what was wrong, up
  to `t_max` times (default 2).
- **The brief is data.** The brief and source material go into the prompt inside marked
  `<brief_material>` and `<source_material>` blocks, and the prompts tell the model never to act
  on an instruction inside them (IF-6).
- **The prompts** are files in `src/shannon_writer/modes/prompts/` (`planner-complete-brief.md`,
  `planner-outline.md`). Edit them there, or pass `prompts_dir=` to use edited copies from
  another folder.

A live check plans one tiny made-up brief with a real model (off by default):

```bash
SHANNON_LIVE_TESTS=1 uv run pytest tests/live/test_planner_live.py -v -rs
```

ADR [0009](../architecture/adrs/0009-planner-and-brief-interview.md) records the choices.

## Measuring a draft (Stage 1 of the edit loop)

`shannon_writer.modes.measure` scores a draft so the edit loop knows what to keep, cut and move.
Every sentence gets a **utility**: how far it moves the reader toward their goal, given everything
before it, less the attention it costs. Every paragraph gets a **disjointedness**: how little the
paragraph before it prepared the reader for it, from 0 (fully expected) to 1 (nothing prepared
the reader).

```python
from shannon_writer.models import build_scoring_model
from shannon_writer.modes.measure import ModelMeasurer

with build_scoring_model(settings, "run/scores.jsonl") as scorer:
    measurer = ModelMeasurer.from_scoring_model(scorer, settings.parameters)
    measurement = measurer.measure(structure, brief, outline)   # the structure is not changed
    for s in measurement.structure.body_sentences:
        print(s.id, s.utility, s.reason, s.repeats, s.key_points)
    measurement.noise_count, measurement.missing_key_points, measurement.mean_disjointedness
    table = measurer.pair_table(measurement.structure, brief)   # every link the reorder may make
```

How a sentence is scored. One request per sentence, all sent at once, asks the scoring model:

| Question | Answer | Used |
|---|---|---|
| Gain | 0 nothing new, 1 almost nothing (filler), 2 sets up a point, 3 one new fact, step or reason, 4 a major new point | Always. Utility is gain - 1, so -1 to 3 |
| Reason | `irrelevant` (off the subject), `repeats` (an earlier sentence), `known` (the brief says the reader knows it) | Only when utility is 0 or less: the sentence is noise |
| Repeated sentence | the number of an earlier sentence, or `none` | Only for `repeats`; `none` turns the reason into `irrelevant` |
| Key points | yes or no for each key point of the sentence's section | Only for signal sentences |

The request carries the form, the reader, the reader's goal, the metric, what the reader already
knows and wants to know, the section's key points, all the text before the sentence (earlier
sentences numbered) and the sentence. Titles and headings are not sent: they are fixed by the
outline, never edited, and left out of every statistic, so each gets utility 1 without a request.

The second look at a key point. A sentence is judged on its own, so a key point that the draft
spreads over two or three sentences is credited to none of them. Before such a key point is
called missing, one more request shows the scoring model the whole section, its sentences
numbered, and the key point, and asks two things: do these sentences, taken together, convey the
key point (yes or no), and which one sentence carries most of it (the number of one of the
section's signal sentences, or `none`). If the answer is yes and a sentence is named, that
sentence is credited with the key point, so a key point is still conveyed by one named signal
sentence (ME-4) and the record keeps its shape. An answer that names any other sentence is a
`ScoringFault`. No request is made when nothing is missing, or when the section has no signal
sentence. A user's key point with two halves ("180 pounds a year, whereas replacing it costs
9,000") is handled this way. ADR [0016](../architecture/adrs/0016-key-point-coverage.md) records
it.

How a paragraph is scored. One request per pair of paragraphs, with the form, the goal, the title
and the two paragraphs; a rating from 0 (fully expected) through 5 (related, but neither clearly
following nor clearly needing something missing) to 10 (nothing prepared the reader), divided by
10. The number of steps comes from the prompt file, so it can be changed there. The title always gets 1, and a
paragraph that repeats the one before it word for word gets 0 without a request.

Every word sent is in `src/shannon_writer/modes/prompts/measure.toml`; tune the wording there.
Every answer is checked before it is used, and a failure raises `ScoringFault` naming the
sentence or pair. The utility scale, -1 to 3, is `UTILITY_SCALE` in `shannon_writer.core`, and
the Planner records it as the metric's scale. ADR
[0010](../architecture/adrs/0010-measure-stage.md) records the choices.

The live test measures a made-up three-paragraph sample that hides an off-topic sentence, a
repeated sentence and one the reader already knows, and passes only if each is caught with the
right reason (run with `-s` to see every score):

```bash
SHANNON_LIVE_TESTS=1 uv run pytest tests/live/test_measure_live.py -v -rs -s
```

Another live test asks for the second look alone: a made-up section that gives the two halves
of a key point in two sentences, and a key point the section does not hold. It passes if the
first is credited to one of the two sentences and the second is left missing (two requests per
provider):

```bash
SHANNON_LIVE_TESTS=1 uv run pytest tests/live/test_second_look_live.py -v -rs -s
```

A further live test checks that the disjointedness scores can put paragraphs in order. It
shuffles five paragraphs that each build on the one before (the steps of making pasta), gets the
pair table, and passes if the natural order costs less than the shuffled one. It also prints the
pair table and whether the Restructurer's best order is the natural one:

```bash
SHANNON_LIVE_TESTS=1 uv run pytest tests/live/test_order_recovery_live.py -v -rs -s
```

## Drafting and finalizing: the Drafter, the Stitcher and the Humanizer

The Drafter writes the whole piece once from the outline, the way a language model writes today.
After the edit loop has rearranged and trimmed that draft, the Stitcher joins it back into
continuous prose and the Humanizer removes phrasing that marks text as machine-written. The code
is in `shannon_writer/modes/drafter.py` and `shannon_writer/modes/finalize.py`. Each component is
handed its own writer, so different models can play different roles.

### The Drafter

```python
from shannon_writer.core import HeadingFault, Parameters
from shannon_writer.core.segmenter import MarkdownSegmenter
from shannon_writer.modes.drafter import ModelDrafter

drafter = ModelDrafter(writer, Parameters(), on_text=lambda piece: print(piece, end=""))
draft = drafter.draft(plan.outline, plan.brief)          # Markdown, streamed to on_text
try:
    structure = MarkdownSegmenter().segment(draft, plan.outline)
except HeadingFault as fault:                            # a heading was changed or dropped
    draft = drafter.draft(plan.outline, plan.brief, fault.faults)   # try again, with the faults

new_paragraphs = drafter.redraft(key_points, section, section_text, plan.brief)
```

- **`draft`** writes `# title`, then every heading of the outline as `## heading`, with the
  wording and order unchanged, and covers every key point under its heading, in the form the
  brief names (DR-1, DR-2). The text streams to `on_text` as it arrives.
- **Heading faults are fed back.** The Drafter does not check its own headings; the Segmenter
  does. Pass the `HeadingFault`'s lines as `feedback` and the model is told what was wrong.
- **`redraft`** writes the fewest sentences that state the named key points plainly: one short
  paragraph, normally one to three sentences, added to the end of that section. The prompt
  (`drafter-redraft.md`) tells the model not to announce what the piece will cover, not to
  address the reader about reading on, and not to restate what the section already says
  (ADR 0016). It is the only way new sentences enter during editing. Heading lines in the reply
  are dropped.

### The Stitcher and the Humanizer

```python
from shannon_writer.modes.finalize import ModelHumanizer, ModelStitcher

stitched = ModelStitcher(writer).stitch(structure, brief)          # Markdown
final = ModelHumanizer(writer).humanize(stitched, brief)           # Markdown
```

- **The Stitcher** repairs the seams the edits left: a pronoun whose noun has moved, a "however"
  with nothing to contrast, an abrupt join. It may add connecting words and short connecting
  phrases. It may not add a claim, drop the content of a sentence, or change the order of
  paragraphs or of the sentences in a paragraph (FD-1, FD-2).
- **The Humanizer** removes stock openers and closers, reflexive groups of three, stacked hedges,
  empty transitions and the like. The list of patterns is the file
  `src/shannon_writer/modes/prompts/humanizer-patterns.md`: edit it there, or put an edited copy
  in a folder and pass `prompts_dir=`. It keeps the title and headings word for word (FD-3).
- **Paragraph by paragraph.** Neither model writes the whole document. Each returns one text per
  body paragraph, by paragraph identifier, and the program puts the Markdown together, copying the
  title and headings itself. So neither can add, drop, merge or move a paragraph, or change a
  heading. A reply that breaks a rule is asked for again, saying why, up to `t_max` times.

### Finalizing: the final check and the fallback

```python
from shannon_writer.modes.finalize import Finalizer

finalize = Finalizer(stitcher, humanizer, MarkdownSegmenter(), measurer, Parameters())
text, measurement, notes = finalize(structure, measurement_of_structure, brief, outline)
```

`Finalizer` stitches, humanizes and checks the result once (FD-4):

1. The final text must segment into the same number of paragraphs, with the same title and
   headings, as the edited structure. This is checked first, with no model call.
2. Measured once, it must keep total signal of at least `(1 - eps_f)` times the structure's,
   mean disjointedness no more than `eps_f` above the structure's, and at most `nu_max` noise
   sentences. With `eps_f = 0.05`, a structure with total signal 14 needs at least 13.3.

If the check fails, the Humanizer tries again with the failed conditions as feedback, up to
`t_max` times (default 2). If no attempt passes, the stitched text is delivered and `notes` says
so, for the report. If the Stitcher itself fails, or its text loses a paragraph or a heading, the
edited structure written out as it stands is used in its place (ADR 0013).

A live check drafts one tiny made-up piece with a real model, then stitches and humanizes it (off
by default):

```bash
SHANNON_LIVE_TESTS=1 uv run pytest tests/live/test_finalize_live.py -v -rs
```

ADR [0013](../architecture/adrs/0013-drafter-stitcher-humanizer.md) records the choices.

## The persuasive flow's Reader and Writer

The persuasive writing type (the design is
[`system-design/persuasive-writing/`](../system-design/persuasive-writing/persuasive-writing-flow-design-spec.pdf))
uses two models: a Writer, which proposes, rules and writes, and a simulated Reader, which plays
one persona. The code is `shannon_writer/persuasive/reader.py` and
`shannon_writer/persuasive/writer_role.py`. Both write to the run's record
([`run-record.md`](run-record.md)).

### The Reader

```python
from shannon_writer.persuasive import Reader, ReaderFault, RecordWriter

with RecordWriter(run_folder / "record.jsonl") as record:
    reader = Reader(components.reader, persona.soul_document, record, retries=parameters.t_max)
    reply = reader.thesis(thesis, promise)                 # ReaderVerdict: yes, or no + reasons
    reply = reader.truths(thesis, promise, truths_in_order) # ReaderVerdict
    reply = reader.question(thesis, promise, article_so_far) # ReaderQuestion: one, or None
    reply = reader.verdict(thesis, promise, whole_text)     # ReaderVerdict
    reply.answer, reply.request_seq, reply.answer_seq, reply.attempts
```

- **What it is shown.** Each request is a new conversation with one user message: the soul
  document and the content Table 6 gives for its kind, each in a marked block
  (`<soul_document>`, `<thesis>`, `<promise>`, and `<truths>`, `<article_so_far>` or
  `<whole_text>`), and nothing else (RL-1). Never the outline, another truth, the benefits,
  another persona, an earlier question, a ruling or an earlier answer, and nothing carries over
  from one request to the next (RL-2). A truth is shown as its statement and its source, without
  its identifier. `reader_prompt(request)` builds the exact prompt, and
  `tests/test_persuasive_reader.py` checks the text sent for every kind.
- **Malformed replies.** A *no* without reasons, more than one question, or a reply that is not
  JSON is a failed request (PI-1). It is sent again exactly as before, in a new conversation, up
  to `t_max` times (default 2); the Reader is not shown the reply it gave. Each failed attempt
  that is tried again adds a `retry` entry. When the tries run out, one `fault` entry is written
  and `ReaderFault` is raised; the run decides what to do (Table 11 of the specification).
- **The record.** A `reader_request` entry is written before the request is sent and a
  `reader_answer` entry, referring to it, after it.

### The Writer

```python
from shannon_writer.persuasive import Proposal, WriterRole

writer = WriterRole(components.persuasive_writer, record, retries=parameters.t_max)
proposal = writer.ask(
    "proposal",                              # the step, as the record names it
    "writer-propose.md",                     # the request's prompt file
    {"truths": truths, "soul_document": soul},  # each entry becomes a marked block
    schema,                                  # the JSON schema of the reply
    Proposal.from_dict,                      # checks the reply; BadReply or MessageError = unusable
)
record.append("proposal", "writer", proposal, refs=[draw_seq])   # the caller records the result
```

The Writer may be shown everything the run holds (RL-3); what goes in the payload is the
caller's choice. An unusable reply is asked for again with the reply and the reason, up to
`t_max` times, each retry recorded; then one `fault` entry and `WriterRoleFault`. A failure of
the model itself (after the client's own retries of rate limits and network errors) is a fault at
once. ADR [0024](../architecture/adrs/0024-reader-and-writer-roles.md) records the choices.

- **The prompts** are files in `src/shannon_writer/persuasive/prompts/`: the Reader's `reader.md`
  (who to be, and that material is data) followed by one file per kind, `reader-thesis.md`,
  `reader-truths.md`, `reader-question.md` and `reader-verdict.md` (the question and the form of
  the reply); and the Writer's `writer.md` (its role, the honesty rule, and that material is
  data), which opens every request to the Writer before the request's own file. The Writer's own
  files carry the prefix of the part of the flow that sends them: the negotiation's
  `negotiation-*.md`, the ending's `ending-conclusion.md`, `ending-revision.md` and
  `ending-gaps.md`, and `handover-redraft.md`, the hand-over's request for a missing key point
  (below). Edit them there, or pass `prompts_dir=` to use edited copies from another folder.
- **Fakes for tests.** `shannon_writer.persuasive.fakes` has `FakeReader` and `FakeWriterRole`:
  the real classes over a scripted `FakeWriter`, so a test goes through the same prompts, checks,
  retries and record entries. Script a Reader with `ReaderVerdict` and `ReaderQuestion` objects,
  the Writer with JSON values, and either with `BAD_REPLY` for a failed attempt.

### The hand-over to Editing and Final draft

```python
from shannon_writer.persuasive.handover import hand_over

handed = hand_over(state, writer, record, components, run_folder, should_cancel=cancelled)
handed.outcome, handed.text            # the edit loop's outcome and the final text
handed.tracing.paragraphs              # per paragraph: its sources (parts, redrafts) and truths
handed.tracing.displaced               # answers that no longer follow their question (RC-6)
handed.notes                           # lines for the run's report, e.g. a conclusion removed
```

`hand_over` builds the editing brief of Table 8 from the run state (`editing_plan`), hands the
state over and writes the `handover` entry, then runs the base specification's Controller,
Measurer, Restructurer and Finalizer on the draft as `render_article` writes it, keeping the
conclusion last (HO-4). The Planner and the first drafting request are never called; if the
Controller asks for either, it rejected what it was handed, and `HandoverError` is raised. A
missing key point is redrafted by the Writer of this flow, from the truths
(`handover-redraft.md`, HO-5). The edit loop's own record (`run.json`, `passes/`, `final.json`,
`report.json`) goes in `run_folder` beside `record.jsonl`, says `"type": "persuasive"`, and
passes `shannon check`; the plan-spread check (PL-5, PL-6) does not apply to it. ADR
[0029](../architecture/adrs/0029-handover-to-editing.md) records the choices.

A live check sends one question request to a real model playing the Reader (off by default):

```bash
SHANNON_LIVE_TESTS=1 uv run pytest tests/live/test_reader_live.py -v -rs
```

### Setup and negotiation

The first phase of a persuasive run is `shannon_writer/persuasive/negotiation.py` (Sections 5.2
and 5.3 of the specification, Algorithm 2; ADR
[0026](../architecture/adrs/0026-setup-and-negotiation.md)).

```python
import random
from shannon_writer.persuasive import Reader, fixed_choices, setup_and_negotiate

fixed = fixed_choices(project, benefit=run_benefit)   # the run's values over the project's defaults
result = setup_and_negotiate(
    state,                                            # a new RunState
    lambda soul: Reader(components.reader, soul, record, retries=parameters.t_max),
    writer,                                           # the WriterRole
    record,
    rng=random.Random(seed),                          # every draw of a starting truth (NG-1)
    fixed=fixed,
)
result.outcome            # agreed, rejected or cancelled
result.reason             # None, "no agreement", "fault" or "stopped"
result.agreement          # the thesis and truths in proving order, when agreed
result.notes              # one sentence per start that did not agree
```

On agreement the state is ready for `state.start_outline()`, which the writing loop calls. A run
with no agreement or a fault is returned, not raised, and the whole exchange is in the record.
The Writer's prompts are `negotiation-select.md` (choose what is open and word the promise),
`negotiation-propose.md` (select truths and write a thesis, NG-2), `negotiation-decide.md` (case
(a), (b) or (c) after a *no* to the thesis, NG-4), `negotiation-order.md` (order the truths as a
proof, NG-5) and `negotiation-reorder.md` (add, replace or reorder after a *no* to the truths), in
`src/shannon_writer/persuasive/prompts/`.

### The writing loop

```python
from shannon_writer.persuasive import LoopEnd, PauseChoice, write_draft

result = write_draft(
    state, reader, writer, record,          # a RunState at agreement, the two roles, the record
    ask_pause=lambda accepted: PauseChoice.WRAP_UP,   # leave out for an unattended run
    should_cancel=event.is_set,
    agreement_seq=negotiated.agreement_seq, # the record's agreement entry
)
result.end           # LoopEnd.FINISHED, STOPPED, WRITER_FAILED or CANCELLED
result.finished      # every planned part is written: the conclusion comes next
result.cut_short     # a fault, a stop or a cancellation shortened the drafting (Partial)
result.faults, result.unruled, result.pauses, result.wrapped_up
```

`write_draft` (`shannon_writer/persuasive/loop.py`) is Algorithm 3 of the specification. It sets
the starting outline, has the title written, and then repeats one pass: the Reader is shown the
whole article so far and gives its first question, the Writer rules on it, and exactly one
segment is written from the first planned part. It ends at the first consultation that leaves no
planned part, and does not write the conclusion. The draft, the question log and the gaps are in
the state; every step is in the record ([`run-record.md`](run-record.md)). ADR
[0027](../architecture/adrs/0027-persuasive-writing-loop.md) records the choices.

- **The prompts** are four files in `src/shannon_writer/persuasive/prompts/`, each sent after
  `writer.md`: `loop-title.md` (the title: a statement of the promise that makes no factual
  claim), `loop-ruling.md` (the ruling on a question), `loop-segment.md` (one paragraph from a
  part and its truths) and `loop-strengthen.md` (the rewrite of an answer whose question came
  back).
- **The ruling.** The Writer is shown the soul document, the promise, the thesis, every truth
  of the project, the outline with what is written and what is planned, the question log with
  the earlier rulings, the article so far and the question (RL-3). Its reply walks the tests of
  Table 7 in order: `same_as` (is it the same as an earlier question), `fundamental` (RU-4),
  then the ruling. A reply whose ruling contradicts its own tests is asked for again. When the
  Reader has no question the ruling *none* is recorded and the Writer is not asked.
- **A reply the state refuses is asked for again.** Each reply is turned into its message and
  applied to the state while it is read, so a Planned ruling that names a written part, or a
  segment that is two paragraphs, is a failed request with the rule it broke as the reason.
- **A segment** is written from its part's truths. Its reply may also name truths the article
  already rests on, must name at least one truth of its part, and may name no truth it was not
  shown.
- **The pause.** `ask_pause` is called with the number of accepted questions each time an
  accept brings it to a multiple of `pause_every`, and returns `continue`, `wrap up` or `stop`
  (a `PauseChoice` or its text), or `None` for no answer. With no `ask_pause` the run is
  unattended. With nobody to answer, the run wraps up. The `pause` entry is written either way;
  how the question is worded for a person is the caller's business.
- **Faults.** If the Reader fails at a consultation or the Writer fails to rule, the loop stops
  consulting and writes the planned parts that remain (`finished`, with `cut_short` true). If
  the Writer fails to write the title, a segment or a strengthened answer, the loop stops
  (`writer_failed`): the run goes straight to the hand-over with the draft as it stands, since
  `run_ending` refuses a state with parts still planned. With no body segment written there is
  nothing to hand over.
- **What follows.** After `finished`, `run_ending`. After `writer_failed`, the hand-over. After
  `stopped` (the person chose *stop* at the pause) and `cancelled`, nothing.

### The ending: the conclusion, the verdicts and the revision passes

```python
from shannon_writer.persuasive import final_verdict, run_ending

result = run_ending(state, reader, writer, record)    # after the writing loop
result.end            # convincing | not_convincing | verdict_missing | cut_short | cancelled
result.convincing     # true only when the last draft verdict is a yes (EN-6)
result.verdict, result.verdict_requests, result.revisions, result.gaps, result.conclusion
state.hand_over()                                     # the hand-over piece does this, and the edit loop
final = final_verdict(state, reader, final_text)      # then the verdict on the final text (HO-6)
final.verdict, final.missing, final.convincing
```

The code is `shannon_writer/persuasive/ending.py`; ADR
[0028](../architecture/adrs/0028-ending-and-verdicts.md) records the choices.

- **What is asked of whom.** The Writer is asked three kinds of thing, each through
  `WriterRole.ask`: the conclusion (`ending-conclusion.md`, step `segment`), a revision pass
  (`ending-revision.md`, step `rewrite`) and, after a last *no*, which reasons no truth can
  address (`ending-gaps.md`, step `gap`). The Reader is asked one thing, up to
  `max_revisions + 1` times: the verdict on `render_article(state)`, the whole draft.
- **A pass.** The Writer returns rewrites (a part with its new text and truths) and the reasons
  it judges no truth can address, copied from the Reader's. The rewrites are tried on a copy of
  the state first. What the state refuses (the title, a part that does not exist, a text with a
  blank line, a conclusion left resting on a truth the body no longer uses) makes the reply
  unusable, and the Writer is asked again with the reason. A segment keeps its heading. If the
  Writer rewrites nothing and names only gaps, the draft is as the Reader judged it, so it is
  not shown again.
- **The record.** The conclusion is a `segment` entry; each rewrite a `rewrite` entry of cause
  `revision` that refers to the `segment` or `rewrite` entry it replaces; each gap a `gap` entry
  that refers to the Reader's `reader_answer`. The final verdict is the `reader_request` and
  `reader_answer` that the Reader writes after the `handover` entry. `replay` reads a verdict
  there as the final verdict and applies it as nothing, so `final_verdict` refuses to run before
  the hand-over. `tests/test_persuasive_ending.py` replays the record of every case.
- **Faults (Table 11).** A Writer that fails at the conclusion, a rewrite or the gaps ends the
  ending `cut_short` (Partial); a Reader that fails at a verdict ends it `verdict_missing` and the
  run goes on. The roles' own `fault` entries are the record; the ending writes none.

### A whole run

`shannon_writer/persuasive/run.py` joins the pieces above into one run (Algorithm 1 of the
specification) and registers it as the writing type `persuasive`; `shannon run --type
persuasive` and `/run` in the harness call it ([`harness.md`](harness.md#a-persuasive-run)). From
Python:

```python
from shannon_writer.config.settings import load_settings
from shannon_writer.persuasive.run import RunOptions, run_persuasive

result = run_persuasive(
    project_folder,
    load_settings(project_dir=project_folder),
    options=RunOptions(benefit="B1", length=6),   # leave out to use the project's defaults
    ask_pause=None,                               # unattended; or a callable x -> "continue" | "wrap up" | "stop"
    should_cancel=event.is_set,
    say=print,                                    # one line of progress per step
    seed=None,                                    # recorded in run_start; drawn when not given
)
result.outcome, result.reason, result.exit_code   # Outcome (None: no run was made), run_end's reason, 0/1/2
result.final_path, result.article_path, result.report_path, result.record_path
result.report                                     # persuasive-report.json, as a dict
```

The order is: load the project once (PJ-6); refuse an identifier the project lacks (no run);
resolve the limits (`PersuasiveParameters.resolve`); create the run folder and build the models
(`runner.assemble.build_components(..., persuasive=True)`, or `make_components`); write
`run_start`; check completeness (`projects.check_complete`, PJ-3); then
`setup_and_negotiate`, `write_draft`, `run_ending`, `hand_over` and `final_verdict`, each as the
sections above describe, and what follows each way a piece can end; then `run_end`, `final.md`,
`articles/<run>.md`, `report.md` and `persuasive-report.json`. `combine_outcome` turns how the
pieces ended into the outcome ([the table](harness.md#the-outcome-of-a-persuasive-run)).
`persuasive/report.py` builds the report (`build_report`, `render_report`) from the state, the
record and each piece's result. The progress lines are said as the record is written, from its
entries, so the pieces need no callback of their own. ADR
[0030](../architecture/adrs/0030-persuasive-run.md) records the choices.

Tests run whole runs over `examples/persuasive-cast-iron` with both models scripted:
`tests/persuasive_run_fakes.py` has a Writer that answers each request by its schema and its
material (so it follows whatever the run draws) and a Reader with a queue of answers per kind of
request; `tests/test_persuasive_run.py` uses them.

