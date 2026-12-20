# The record of a persuasive run

A run of the `persuasive` type writes every turn to one record as it happens: every request to the
Reader and its answer, every decision of the Writer with its reason, every text the Writer
produced, every change to the outline, every human decision and every random draw (RC-1). This
page is the contract for that record. Code that writes an entry must write it as described here,
and code that reads the record (replay, the report, conformance checks) may rely on it.

The specification is [`system-design/persuasive-writing/persuasive-writing-flow-design-spec.pdf`](../system-design/persuasive-writing/persuasive-writing-flow-design-spec.pdf):
Section 6, Tables 9 and 10, and RC-1 to RC-5. The code is
`src/shannon_writer/persuasive/record.py` (the file) and
`src/shannon_writer/persuasive/messages.py` (the messages most entries carry).

## The file

- One file of [JSON Lines](https://jsonlines.org/), UTF-8: one entry per line, each line ending
  with `\n`. The suggested name is `record.jsonl` in the run's folder (`RECORD_FILE`).
- It only ever grows (RC-2). An entry, once written, is never changed or removed. A rewritten
  segment is a new entry whose `refs` name the entry it replaces.
- It is created readable and writable by its owner only (mode `0600`), because it holds the
  project's text and the article (PI-6).
- It is kept whatever the outcome: Rejected, Partial, or a fault (RC-5).

Each line is a JSON object with exactly these six fields, in this order:

| Field | Type | Meaning |
|---|---|---|
| `seq` | integer | The sequence number: 1 for the first entry, rising by one with no break |
| `time` | text | When the entry was written, UTC, ISO 8601 with microseconds: `2026-12-20T14:03:07.123456Z` |
| `kind` | text | One of the kinds below |
| `actor` | text | `writer`, `reader`, `controller` or `human`: who the entry comes from |
| `data` | object | The entry's content, as given for its kind below |
| `refs` | list of integers | The `seq` of earlier entries this one refers to, in the order given for its kind; `[]` if none |

```json
{"seq": 7, "time": "2026-12-20T14:03:13.000000Z", "kind": "reader_answer", "actor": "reader", "data": {"verdict": "no", "reasons": ["I have heard that cast iron rusts."]}, "refs": [6]}
```

## Writing and reading it

```python
from shannon_writer.persuasive import (
    Actor, EntryKind, ReaderRequest, ReaderVerdict, RecordWriter, read_record,
)

with RecordWriter(run_folder / "record.jsonl") as record:      # clock= for tests
    request = ReaderRequest.thesis_request(soul, thesis, promise)
    asked = record.append(EntryKind.READER_REQUEST, Actor.CONTROLLER, request)
    record.append(EntryKind.READER_ANSWER, Actor.READER, ReaderVerdict.yes(), refs=[asked])

contents = read_record(run_folder / "record.jsonl")
contents.entries          # tuple of Entry, in order; contents.entry(seq) finds one
contents.of_kind("ruling", "segment")
contents.complete         # False if the last line was cut short; its text is contents.cut_short
```

- `RecordWriter(path, clock=utc_now)` creates the file, and its folder, if missing. It refuses a
  file that already holds anything, even a part of a line: starting a new run on a used record is
  an error (`RecordError`). Resuming a run is not supported.
- `append(kind, actor, data, refs=())` writes one entry, flushes it, and returns its `seq`.
  `data` is a mapping of JSON values or a message (anything with `to_dict`). It refuses, and
  writes nothing for, an unknown kind, an actor that may not write that kind (the table below),
  data that is not JSON (`NaN` included), and a ref that does not name an earlier entry.
- The writer has no method that changes, removes or reorders an entry. It opens the file with
  `O_APPEND` and never with `O_TRUNC`. `read_record` only reads.
- `read_record(path)` checks that every line is an entry and that `seq` runs 1, 2, 3, ... with no
  break, and raises `RecordError` naming the line if not. A last line with no line ending is what
  a run interrupted mid-write leaves behind. It is left out of `entries` and returned in
  `cut_short`, and is not an error, even if its text happens to be a whole entry. Two reads of a
  growing record agree on every entry they both hold.

The Reader (`persuasive.reader.Reader`) writes the `reader_request`, `reader_answer`, `retry` and
`fault` entries of its own requests, and `persuasive.writer_role.WriterRole` the `retry` and
`fault` entries of a request to the Writer. The entry of a Writer's result is written by the code
that asked for it ([`components.md`](components.md#the-persuasive-flows-reader-and-writer)).

To read a record as a person, one entry to a line, run [`shannon record`](harness.md#reading-a-run-shannon-record); it prints a short summary of each entry and no project or article text unless `--json` is given.

`read_record` does not check `data` against the shapes below. To rebuild a message, call its
`from_dict` on `entry.data`; `reader_answer_from_dict` picks the right one of the Reader's two
answer messages.

## Identifiers

- Truths, benefits and personas keep the identifiers their project gives them.
- **Parts** are named by the Controller `p1`, `p2`, ... in the order they are created: the proof
  steps of the starting outline in agreed order, then each answer part as it is accepted. Two
  identifiers are reserved: `title` for the title (segment `a_0`) and `conclusion` for the
  conclusion. They are never parts of the outline.
- **Questions** are named by the Controller `q1`, `q2`, ... in the order the Reader asked them. A
  consultation whose answer is *none* gets no identifier.
- **Starts** are numbered from 1 (NG-1, NG-7).

A segment is identified by its part: the segment of part `p3` is the text written from `p3`, and
its latest text is the last `segment` or `rewrite` entry for `p3`.

## Entry kinds

| Kind | Actor | `data` | `refs` |
|---|---|---|---|
| `run_start` | controller | the run's settings and the project's snapshot | none |
| `selection` | writer | `Selection` | none |
| `draw` | controller | the starting truth of a start | none |
| `proposal` | writer | `Proposal` | the draw |
| `decision` | writer | `NegotiationDecision` | the Reader's *no* |
| `ordering` | writer | `Ordering` | the Reader's answer it follows |
| `reader_request` | controller | `ReaderRequest` | none |
| `reader_answer` | reader | `ReaderVerdict` or `ReaderQuestion` | the request |
| `agreement` | controller | the agreed thesis and truths | the two *yes* answers |
| `outline_change` | controller | the change and the whole outline after it | its cause |
| `ruling` | writer; controller for *none* | `Ruling` | the Reader's answer |
| `segment` | writer | `Segment` | none |
| `rewrite` | writer | `Rewrite` | the entry replaced, then its cause |
| `gap` | controller after a Gap ruling; writer from a verdict | the gap | its source |
| `pause` | human if answered; controller otherwise | `Pause` | the ruling that reached it |
| `handover` | controller | `EditingBrief` | none |
| `redraft` | writer | a missing key point redrafted (HO-5) | the hand-over |
| `edit_pass` | controller | `PassRecord` of `core.record` | the hand-over |
| `fault` | controller | the failed request | the request, for the Reader |
| `retry` | controller | the failed attempt | the request, for the Reader |
| `run_end` | controller | the outcome | none |

Where `data` is a message, it is exactly that message's `to_dict()`, so
`Message.from_dict(entry.data)` gives the message back. The sections below give every field.

### `run_start`

The first entry of every run, written once the project and its version, the type, the
parameters and the model for each role are fixed (Algorithm 1, line 1), and before the
project's completeness is checked. A run on an incomplete project writes this entry and then a
`run_end` with the outcome `rejected` (PJ-3).

```json
{
  "type": "persuasive",
  "project": {"name": "Cast-iron pans", "version": "3f9a0c1d2b4e", "type": "persuasive",
              "defaults": {"persona": "home-cook", "benefit": null, "starting_truth": null,
                           "length": null},
              "persuasive": {},
              "truths": [{"id": "t1", "statement": "...", "source": null}],
              "benefits": [{"id": "b1", "statement": "..."}],
              "personas": [{"id": "home-cook", "name": "Home cook", "soul_document": "..."}]},
  "parameters": {"max_starts": 3, "max_rounds": 3, "answers_per_question": 1, "pause_every": 20,
                 "max_revisions": 2, "length": 8, "accept_rate": 0.4, "min_truths": 3},
  "models": {"writer": {"provider": "anthropic", "model": "..."},
             "reader": {"provider": "google", "model": "..."}},
  "attended": false,
  "fixed": {"benefit": null, "persona": "home-cook", "starting_truth": null, "length": null},
  "seed": 2718281828
}
```

- `project`: the project's snapshot as `ProjectContent.to_dict()` gives it (`shannon_writer.projects`):
  its name and version, and the text of every truth, benefit and persona as it stood at the
  start, since the Writer may be shown all of it (PJ-6, RL-3). The truths have the fields of
  `TruthText`.
- `parameters`: the values in force for the run, after PJ-5's overrides, as
  `PersuasiveParameters.to_dict()` gives them (`shannon_writer.persuasive.parameters`).
- `models`: which model plays each role (RL-4). If one model plays both, both entries name it.
- `attended`: whether a human is available to answer the pause (WL-10).
- `fixed`: the values of IN-4 fixed for the run, by the project's defaults or when it was started
  (a value given at the start wins); `null` where the Writer will choose.
- `seed`: the seed of the run's random source (a whole number). Every draw of a starting truth
  (NG-1) comes from `random.Random(seed)`, so a run with the same seed and the same replies draws
  the same truths. It is drawn when the run does not give one.

### `selection`

Written once the benefit, the persona and the promise are fixed (Section 5.2). The Writer always
words the promise, so the actor is the writer. `data` is a `Selection`:

| Field | Type | Meaning |
|---|---|---|
| `benefit` | text | The benefit's identifier |
| `persona` | text | The persona's identifier |
| `promise` | text | The benefit as worded to the persona |
| `benefit_reason` | text or null | The Writer's reason, if it chose the benefit; `null` if it was fixed |
| `persona_reason` | text or null | The Writer's reason, if it chose the persona; `null` if it was fixed |

### `draw`

Written at the beginning of each start, when its starting truth is drawn at random or taken as
fixed (NG-1).

| Field | Type | Meaning |
|---|---|---|
| `start` | integer | The start's number, from 1 |
| `truth` | text | The starting truth's identifier |
| `fixed` | boolean | True if it was fixed for the run (first start only), false if drawn |
| `candidates` | list of text | The untried truths it was drawn from, in project order; `[]` when fixed |

### `proposal`

The Writer's selection and thesis for a start (NG-2). `refs`: `[the draw]`. `data` is a
`Proposal`: `starting_truth` (text), `truths` (list of identifiers, the set `S`, containing the
starting truth) and `thesis` (text).

### `decision`

The Writer's decision after a *no* to the thesis (NG-4). `refs`: `[the reader_answer it responds
to]`. `data` is a `NegotiationDecision`:

| Field | Type | Meaning |
|---|---|---|
| `case` | `"a"`, `"b"` or `"c"` | (a) truths can address the reasons; (b) the thesis is sound, change the truths or wording; (c) the start is abandoned |
| `reason` | text | The Writer's reason |
| `truths` | list of text | The revised `S` for (a) and (b); `[]` for (c) |
| `thesis` | text or null | The revised thesis for (a) and (b); `null` for (c) |

After (a) or (b) the next entry of the start is a new `reader_request` of kind `thesis`: a new
round. After (c), or when the rounds run out, the next start begins with a `draw`.

### `ordering`

The selected truths in proving order (NG-5), written after the thesis is accepted, and again after
each *no* to the truths with the truths added, replaced or reordered. `refs`: `[the reader_answer
it follows]`. `data` is an `Ordering`: `truths` (list of identifiers).

### `reader_request`

Every request to the Reader, with its full content (Table 6, RL-1). Written by the Controller
before the request is sent, so a call that never returns is visible as a request without an
answer. `data` is a `ReaderRequest`:

| Field | Type | Meaning |
|---|---|---|
| `kind` | `"thesis"`, `"truths"`, `"question"` or `"verdict"` | The kind of request |
| `soul_document` | text | The persona's soul document, carried by every request |
| `thesis` | text | The thesis |
| `promise` | text | The promise |
| `truths` | list of `{"id", "statement", "source"}` | The selected truths in order, for `truths` only; `[]` otherwise |
| `text` | text or null | The article so far (`question`) or the whole text (`verdict`); `null` otherwise |

For a `question` request and a draft `verdict` request, `text` is the article as `render_article`
of `persuasive.state` gives it: the title as a `#` line, each heading as a `##` line above its
paragraph, and one blank line between blocks.

A retried request is not written again: each failed attempt adds a `retry` entry that refers to
this one (PI-2). The draft verdict (EN-4) and the final verdict after Final draft (HO-6) are both
`verdict` requests; the final one comes after the `edit_pass` entries, and its `text` is the
final text.

### `reader_answer`

The Reader's answer to a request. `refs`: `[the reader_request]`. Exactly one per request that
succeeded. `data` is a `ReaderVerdict` for thesis, truths and verdict requests:

| Field | Type | Meaning |
|---|---|---|
| `verdict` | `"yes"` or `"no"` | The answer |
| `reasons` | list of text | The reasons; at least one with `"no"` |

and a `ReaderQuestion` for question requests: `question`, the one question as text, or `null`
for *none*.

### `agreement`

Written when both negotiations of a start have ended in *yes* (NG-8). `refs`: `[the thesis yes,
the truths yes]`.

| Field | Type | Meaning |
|---|---|---|
| `start` | integer | The start that agreed |
| `thesis` | text | The agreed thesis |
| `truths` | list of text | `S` in the agreed proving order |

### `outline_change`

Written when the outline is set or changed: the starting outline at agreement, a part added by
an Accept, a part moved by a Planned, and the planned parts reordered after an Accept (WL-8).
Writing a segment does not change the outline: it advances the pointer by one, which the
`segment` entry implies.

| Field | Type | Meaning |
|---|---|---|
| `change` | `"start"`, `"add"`, `"move"` or `"reorder"` | What happened |
| `parts` | list of text | The parts added or moved; every part for `start` and `reorder` |
| `outline` | list of `Part` | The whole outline after the change: written parts first, in written order, then planned parts in order |
| `pointer` | integer | The number of parts already written |
| `reason` | text or null | The Writer's reason, for `reorder`; `null` otherwise |

A `Part` is `{"id", "origin", "truths", "question", "heading"}`: `origin` is `"proof"` or
`"answer"`, `truths` the identifiers it will rest on, `question` the identifier of the question
an answer part answers (`null` for a proof step), `heading` text or `null`.

`refs`: for `start`, `[the agreement]`; for `add` and `move`, `[the ruling]`; for `reorder`,
`[the ruling of the Accept]`.

Every Planned ruling is followed by its `move`, also when the part it names was already the next
one and the outline did not change. For `reorder`, the parts of the Accept stay directly after
the pointer and only the planned parts after them change order.

### `ruling`

Written for every consultation: the Writer's ruling on a question, or, when the Reader had no
question, the ruling `none`, which the Controller records without asking the Writer (Table 7).
`refs`: `[the reader_answer ruled on]`. `data` is a `Ruling`:

| Field | Type | Meaning |
|---|---|---|
| `kind` | text | `none`, `strengthen`, `repeat`, `reject`, `planned`, `accept` or `gap` |
| `question` | text or null | The question's identifier; `null` only for `none` |
| `reason` | text | The reason; for `none`, the Controller's ("The Reader had no question.") |
| `earlier` | text or null | For `strengthen` and `repeat`: the identifier of the question it repeats; `null` otherwise |
| `part` | text or null | For `planned`: the planned part to move; `null` otherwise |
| `new_parts` | list | For `accept`: one or more `{"truths": [...], "heading": text or null}`; `[]` otherwise |

The effects follow as their own entries: `outline_change` for planned and accept, `rewrite` for
strengthen, `gap` for gap, and `pause` when an accept brings `x` to a multiple of `X_max`.

### `segment`

A segment written (WL-3): the title, a body segment, or the conclusion (EN-2). `data` is a
`Segment`:

| Field | Type | Meaning |
|---|---|---|
| `part` | text | The part written, or `title`, or `conclusion` |
| `heading` | text or null | The heading written with it, if the part has one (WL-7); always `null` for the title |
| `text` | text | The paragraph (for the title, the title) |
| `truths` | list of text | β, the truths it rests on: at least one, except for the title, which has none |

A body segment's purpose (WL-6) is its part's origin, in the latest `outline_change`.

### `rewrite`

A segment rewritten in place, by a Strengthen ruling (RU-3) or a revision pass (EN-5).
`refs`: `[the segment or rewrite entry it replaces]`, followed for a Strengthen by `the ruling`.
`data` is a `Rewrite`:

| Field | Type | Meaning |
|---|---|---|
| `part` | text | The part whose segment is replaced, or `conclusion`; never `title` |
| `cause` | `"strengthen"` or `"revision"` | Why |
| `heading` | text or null | The heading |
| `text` | text | The new text |
| `truths` | list of text | The new β, at least one |

The `rewrite` of a Strengthen comes after its `ruling` and before the next `segment`. A revision
pass has no entry of its own: it is the `rewrite` entries of cause `revision` between a draft
verdict's `reader_answer` (*no*) and the next `verdict` request. A `verdict` request that follows
a draft *no* with no `rewrite` between them is a pass that rewrote nothing, and counts as one.

### `gap`

A question that matters to this reader and that no truth can answer (RU-7), or a reason in a
verdict the Writer judges no truth can address (EN-7). Written by the Controller after a `gap`
ruling, and by the Writer from a verdict. `refs`: `[the ruling]` or `[the verdict's
reader_answer]`.

| Field | Type | Meaning |
|---|---|---|
| `source` | `"ruling"` or `"verdict"` | Where it came from |
| `question` | text or null | The question's identifier, for a ruling; `null` for a verdict |
| `text` | text | The question, or the verdict's reason |

### `pause`

The pause (WL-10), and how it was answered. The actor is `human` when a human chose, and
`controller` when nobody did: the run is unattended, or the human did not answer, and the
outcome is *wrap up*. `refs`: `[the ruling that brought x to the multiple]`. `data` is a `Pause`:

| Field | Type | Meaning |
|---|---|---|
| `x` | integer | The number of accepted questions |
| `attended` | boolean | Whether the run is attended |
| `choice` | `"continue"`, `"wrap_up"`, `"stop"` or null | The human's choice; `null` when there was none |

### `handover`

Written once the editing brief is fixed, after the last draft verdict (HO-1). `data` is an
`EditingBrief` (Table 8):

| Field | Type | Meaning |
|---|---|---|
| `overall_thought` | text | The thesis |
| `reader_goal` | text | To obtain the benefit |
| `form` | text | `Persuasive article` |
| `reader` | text | The soul document |
| `title` | text | The title |
| `sections` | list of text | The draft's headings in order; `[]` for one section anchored by the title (HO-3) |
| `key_points` | list of `{"part", "statement", "weight"}` | One per body segment: the statement of its purpose, weight 1 |
| `fixed_last` | text or null | The part whose paragraph must stay last: `conclusion` (HO-4); `null` for a draft handed over with no conclusion because a fault cut it short (Table 11) |
| `truths` | list of `{"id", "statement", "source"}` | The truths, as source material |

`persuasive.handover.hand_over` writes it, after `RunState.hand_over`, and then runs the edit
loop and the final draft of the base specification on the draft (Algorithm 4, lines 8 and 9).
The `Brief` and `Outline` the edit loop reads are built from the same values; they are in the
run folder as the edit loop's own `brief.json` and `outline.json` (ADR 0029).

### `redraft`

The edit loop found a key point missing and asked for it to be redrafted, and the Writer wrote
it (HO-5). Written by the hand-over's Drafter as the edit loop asks, so before the `edit_pass` of
the pass that asked. `refs`: `[the handover]`. A redraft the Writer could not give after its
retries has a `fault` entry (step `redraft`) instead, and the edit loop carries on without it.

| Field | Type | Meaning |
|---|---|---|
| `key_points` | list of text | The parts whose purpose the new text conveys: the key points of the editing brief that were missing |
| `section` | integer | The section it goes in: 0 for the one under the title, then one per heading |
| `heading` | text | That section's heading, or the title for section 0 |
| `text` | text | The new text, with no heading |
| `truths` | list of text | β, the truths the new text rests on: at least one (WL-5) |

The edit loop's `run.json` lists the same redraft under `redrafts`, with the identifiers its
sentences were given, so each sentence of the final text can be traced to the truths it rests on
(HO-7).

### `edit_pass`

One pass of the edit loop of the base specification, in order, between the hand-over and the
final verdict. `data` is a `PassRecord` of `shannon_writer.core.record`, as its `to_dict` gives
it: the same as the pass's file `passes/pass-NNN.json` in the edit loop's own record, where `NNN`
is its `number`. `refs`: `[the handover]`. It is written as the pass ends; a pass that a cancel
cut short is written when the edit loop returns.

### `fault`

A request to the Writer or the Reader failed after its retries (Table 11), or the run met
another fault. What the run does next is in the entries that follow, ending with `run_end`. A
`fault` written during the writing loop ends consulting: no `question` request follows it, and a
question it left without a `ruling` stays unruled.
`refs`: `[the reader_request]` for a Reader request; `[]` otherwise.

| Field | Type | Meaning |
|---|---|---|
| `role` | `"writer"`, `"reader"` or `"controller"` | Whose step failed |
| `step` | text | For the Reader, the request kind; for the Writer, the kind of entry its output would have made (`proposal`, `ruling`, `segment`, ...) or a short name for a step that makes none |
| `attempts` | integer | How many attempts were made |
| `error` | text | What was wrong with the last one |

### `retry`

An attempt at a request failed and the request is about to be made again (PI-2). A retry is not
a new round, consultation or pass. With `T_max` retries there are at most `T_max` `retry`
entries for a request; if the last attempt also fails, a `fault` follows. `refs`: `[the
reader_request]` for a Reader request; `[]` otherwise.

| Field | Type | Meaning |
|---|---|---|
| `role` | `"writer"` or `"reader"` | Whose request |
| `step` | text | As for `fault` |
| `attempt` | integer | The attempt that failed, from 1 |
| `error` | text | Why it failed, such as the `MessageError` that refused its output |
| `output` | text or null | The raw output that was refused, if there was one |

### `run_end`

The last entry of every run that ends normally, with its outcome. A run that is killed leaves no
`run_end`, and possibly a last line cut short.

| Field | Type | Meaning |
|---|---|---|
| `outcome` | `"converged"`, `"bounded"`, `"partial"` or `"rejected"` | The outcome of the base specification |
| `reason` | text or null | Why a run was Rejected or Partial: `incomplete project`, `no agreement`, `stopped` (a *stop* at the pause, or Ctrl-C), `fault`; `null` otherwise |
| `notes` | list of text | Anything else a reader of the record must know, in plain words: first the facts of Section 8 that are true (the pause was reached, gaps were found, a verdict was *no*), then the rest, such as why negotiation failed or that one model played both roles |

[`harness.md`](harness.md#the-outcome-of-a-persuasive-run) gives the outcome and the reason for
each way a run can end. A run on an incomplete project writes `run_start` and then `run_end` and
nothing between them.

## The order of a run

For the worked example of the specification (Section 9.2), the record reads:

1. `run_start`, `selection`.
2. `draw` (start 1), `proposal`; `reader_request` (thesis), `reader_answer` (*no*); `decision`
   (case a); `reader_request` (thesis), `reader_answer` (*yes*); `ordering`; `reader_request`
   (truths), `reader_answer` (*yes*); `agreement`; `outline_change` (start).
3. `segment` (title); then for each consultation: `reader_request` (question), `reader_answer`,
   `ruling`, any `outline_change`, `rewrite`, `gap` or `pause` the ruling causes, and the next
   `segment`.
4. `segment` (conclusion); `reader_request` (verdict), `reader_answer`; any `rewrite` entries of a
   revision pass and the verdict again.
5. `handover`; one `edit_pass` per pass, each after any `redraft` its pass asked for;
   `reader_request` (verdict) on the final text, `reader_answer`; `run_end`.

Replaying these entries in order rebuilds the outline and the article at every step without a
request to a model (RC-4). `replay` of `persuasive.state` does it: it applies each entry to a new
state as the operation it records, under the rules of the run, and refuses a record whose
`outline_change`, `agreement` or `gap` entries are not the ones it rebuilds.
[`persuasive-state.md`](persuasive-state.md) lists the operation each entry is applied as.
