# 0029. Handing the persuasive draft over to Editing and Final draft

Status: accepted (2026-12-20)

## Context

The persuasive writing flow (`system-design/persuasive-writing/`) writes its own draft and then
hands it, with the editing brief of Table 8, to the edit loop and the final draft that the
program already has (Algorithm 4, lines 8 and 9; WT-5, HO-1 to HO-5). Both run in full (HO-2),
with two restrictions: the conclusion stays last (HO-4), and a missing key point is redrafted by
the Writer of this flow under the honesty rule (HO-5). Afterwards the report must give the truths
each final paragraph rests on (HO-7) and every answer that Editing separated from the segment
that raised its question (RC-6).

The edit loop already accepts a ready plan and a ready draft, and can keep a paragraph in last
place (ADR 0023). This record covers the code between the two: `persuasive/handover.py`. The
final verdict (HO-6) is not part of it.

## Decision

### 1. Table 8 becomes a `Brief`, an `Outline` and a `Plan`

`editing_plan(state)` builds the editing brief (`EditingBrief`, written as the `handover` entry)
and, from the same values, the `Plan` the Controller reads. Where Table 8 does not say what a
field of the base specification's brief or outline holds, this is the choice:

| Field | Value | Why |
|---|---|---|
| Key point identifier | The part's identifier (`p3`) | It is unique, the record already uses it, and the Utility Scorer only needs it to be unique (ME-4). It makes tracing a missing key point back to its segment trivial |
| Key point statement | "Answer the reader's question: ..." for each question the segment answers, then "Prove to the reader: ..." with the statements of its part's truths for a proof step. A proof step moved up by a Planned ruling gets both | WL-6 says a purpose is the question it answers or the proof step it carries; the Utility Scorer judges a sentence against the statement, so it must say what the paragraph is for in words, not by identifier |
| The conclusion | No key point | Table 8 gives one per body segment, and the conclusion is not a body segment (Definition of the article). It is kept by HO-4, not by a key point |
| Sections | The title's section holds the segments before the first heading; each heading opens a section holding its segment and those that follow it, until the next heading. The conclusion goes in the last section, with its own heading if it has one | One per heading in the draft (HO-3 for none). A heading belongs to one segment (WL-7), so it anchors the segments after it as the Segmenter reads them |
| Thought part (PL-6) | The thesis for the title's section; the key point statements of the section for the others (the thesis when it has none) | Nothing in Table 8 maps to it, the Drafter that reads it is never called, and the conformance check only asks that it is not empty |
| Length budget | The words of the section's segments in the draft (at least 1) | The draft is written, so its length is a fact, not a plan |
| `target_length` | The words of the draft | The same |
| Reader's goal | "To obtain this benefit: " and the benefit's statement | Table 8: "To obtain the benefit b". The metric is `metric_for(brief)`, as the Planner derives it (PL-2) |
| Brief headings | The draft's headings, each with the statements of its section's key points, all supplied | So the brief matches the outline, as after planning |
| Source material | One line per truth: `t1: statement (source: ...)` | The truths, as data (IF-6) |

A draft cut short by a fault may have no conclusion (Table 11). Then nothing is fixed last:
`fix_last_paragraph` is false and the editing brief's `fixed_last` is `null`. `EditingBrief`
now allows that; before, it required text.

### 2. The Controller, built without the Planner's checks

`editing_controller(components, drafter)` builds a `PersuasiveController`, a subclass of
`Controller` whose only difference is `writing_type = "persuasive"`, so `run.json` says
`"type": "persuasive"` (ADR 0021 left the attribute for this). It is wired from the run's
`Components` as `Components.controller()` wires the outlined Controller (`scoring_retries=0`,
`usage=`), with `outline_check=None`: PL-5 and PL-6 are requirements on the Planner and do not
apply to the hand-over (Section 5.6). `Components.controller()` and `check_outline` are not
changed, so an outlined run is exactly as it was.

The Planner is `HandedOverPlanner` and the first drafting request is `PersuasiveDrafter.draft`.
Both raise `HandoverError`. The Controller calls them only when it rejected the plan or the draft
it was handed, and then falling back to a model would hide a bug in the hand-over.
`HandoverError` is a `RuntimeError`, not a `Fault`, so the Controller does not catch it: it marks
`run.json` failed and the error passes out of `hand_over`.

### 3. The redraft of a missing key point (HO-5)

`PersuasiveDrafter.redraft` asks the Writer of this flow through `WriterRole`, with
`handover-redraft.md` after `writer.md`. It is shown the thesis, the promise, the soul document,
every truth, each missing purpose with the truths its original segment rested on, and the
section as it now stands. It returns the text and the truths it rests on; a reply with no truth,
an unknown truth or a heading line is asked for again with the reason (PI-1).

The new text is recorded in a new entry kind, **`redraft`** (actor `writer`, refs the hand-over),
with the parts it stands for, the section, the text and its truths. Table 10 of the
specification lists no entry for it, and the existing kinds do not fit: a `segment` or `rewrite`
after the hand-over is refused by replay, which is right, because a redraft does not change the
run state. Replay ignores `redraft` as it ignores `edit_pass`.

A redraft the Writer cannot give after its retries is a `WriterRoleFault`, which is a `Fault`.
The Controller already handles a failed redraft (the key point is left missing, the loop carries
on, and the run is Partial, ADR 0016), so nothing new is needed. `WriterRole` writes the one
`fault` entry.

### 4. `edit_pass` entries

`docs/run-record.md` makes an `edit_pass` entry's `data` the `PassRecord` itself, and that
contract wins over a pointer to the pass file: the data equals the file `passes/pass-NNN.json`,
whose `NNN` is the entry's `number`. The entries are written from the Controller's progress
events, as each pass ends, so a `redraft` comes before the `edit_pass` of the pass that asked for
it. A pass that a cancel cut short sends no event; it is written when the Controller returns.

### 5. `plan-spread` does not apply to a persuasive record

`core.conformance.PLANNER_FREE_TYPES` is `{"persuasive"}`. For a record whose `run.json` names
one of these types, `plan-spread` (PL-5, PL-6) is *not applicable*, with a summary that says the
outline was handed over and PL-5 and PL-6 are requirements on the Planner. The type is named
explicitly rather than "every type but outlined", so a future type that does use the Planner is
still checked. Every other check, and every check of an outlined record, is unchanged. A
persuasive run therefore shows 13 checks in `shannon check`: 12 passed and 1 not applicable.

### 6. Tracing each paragraph to its truths (HO-7)

A segment is one paragraph (ADR 0025), so the body paragraphs of the handed-over draft, as the
Controller segmented it (the structure of pass 1), are the segments in order, one to one. The
hand-over checks that, word for word, and raises `HandoverError` if it does not hold. Sentences
keep their identifiers through every operation of the edit loop, and a redraft's sentences get
new identifiers that `run.json` lists under `redrafts`, in the order the Drafter was called. So
every sentence of the edited structure maps to one source: a segment (by part, or `conclusion`)
or a redraft (`redraft-1`, ...). A paragraph's truths are the union of its sources' truths, in the
project's order. Only body paragraphs are listed: the title and headings make no claim.

**The level reported (the decision the task left open).** The Stitcher and the Humanizer do not
return a document: they return one text per body paragraph, keyed by identifier, and the
Markdown is put together in code with the title and headings copied (ADR 0013). The final check
then requires the same number of paragraphs and the same title and headings (FD-1, FD-3), and
every fallback (the stitched text, the rendered structure) has passed that same structural check
or is the structure itself. So the final text's body paragraphs are the edited structure's, in
order, one to one, and the truths are reported **for each paragraph of the final text**.

Because a Finalizer is injectable, this is checked on every run: the final text is segmented
and compared with the edited structure (kinds, sections, title and headings). If they do not
match, the truths are given for each paragraph of the edited structure instead, `Tracing.level`
is `"edited"`, and a note says so.

### 7. Displaced answers (RC-6)

The answers of a question are the written parts its Accept created or its Planned ruling moved.
The segment that raised it is the last body segment of the prefix it was asked after (the title
when asked after the title). Order is read source by source, from the surviving body sentences
in reading order, ignoring headings, since a heading travels with its paragraph (WL-7).

An answer *directly follows* the segment that raised its question when the source just before
its first sentence is that segment, or is another answer to the same question that directly
follows it (an Accept with two parts writes them one after the other). An answer is reported
when it directly followed in the handed-over draft and does not after Editing: "no longer" in
RC-6. An answer that did not directly follow even in the draft (a second answer part with a later
question's answer written between them) is not reported. An answer removed whole, and an answer
whose raising segment was removed whole, are reported, and `why` says which.

### 8. A conclusion removed whole: a question for the specification's author

HO-4 lets noise be removed from the conclusion, and a paragraph cannot be empty, so a conclusion
whose every sentence the Measurer scores as noise is removed (ADR 0023). A conclusion that sums up
the body may well be scored as repeating it. The hand-over does not prevent this and does not put
the conclusion back: either would change the edit loop, which HO-2 says runs as specified. It
detects it after the edit loop (`Tracing.conclusion_removed`) and adds a note to the result,
which the run's report and `run_end` entry should carry, so an article with no conclusion is
never handed back silently.

**Question for the specification's author:** should HO-4 protect the conclusion from removal as
noise, for example by exempting its sentences from the prune step, by keeping its signal
sentence when it would be emptied, or by asking the Writer to rewrite it when it is removed?
Each of these is a change to the edit loop, so it belongs in the specification.

## Consequences

- An outlined run is unchanged: `Components.controller()`, `check_outline` and the Controller are
  untouched, and its record gets the same checks.
- `EntryKind` has twenty-one kinds; `docs/run-record.md` documents `redraft`, and that
  `fixed_last` may be `null`.
- The Controller's own record and the persuasive record live in the same run folder. The
  Controller's record is what `shannon check` reads; the persuasive record copies each pass.
- The hand-over raises rather than recovers when the Controller rejects what it was handed. A
  draft whose paragraph happens to read as a heading (a one-line paragraph whose words are a
  heading's) would do that; the state does not refuse such a segment today.
