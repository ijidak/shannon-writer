# The state of a persuasive run

A run of the `persuasive` type has one part with no model in it: the state of the run and the
rules for changing it. Everything that calls a model sits on top of it, so the rules of the
specification are enforced here once. This page is for code that drives a run (the negotiation,
the writing loop, the ending) and code that checks one afterwards. It says what the state holds,
what each operation does and refuses, and how each is written to the record.

The specification is [`system-design/persuasive-writing/persuasive-writing-flow-design-spec.pdf`](../system-design/persuasive-writing/persuasive-writing-flow-design-spec.pdf):
Section 4 (the state and Invariants 1 to 5), Section 5.5 (Table 7, the rulings), and the
requirements NG, WL, RU, EN and PI-1. The code is `src/shannon_writer/persuasive/state.py`. The
decisions it makes where the specification is silent are in
[ADR 0025](../architecture/adrs/0025-persuasive-run-state.md). The record it is written to is
described in [`run-record.md`](run-record.md).

The module calls no model, and reads no file except when `replay` is given a path.

## A run in one screen

```python
from shannon_writer.persuasive import (
    CONCLUSION, TITLE, NewPart, Ordering, Proposal, ReaderVerdict, Rewrite, Ruling, RulingKind,
    RunState, Segment, Selection, StateError, check_invariants, render_article,
)

state = RunState(project, parameters)          # a ProjectContent and PersuasiveParameters

state.select(Selection("b1", "home-cook", promise))                    # setup
state.begin_start("t1")                                                # negotiation
state.propose(Proposal("t1", ("t1", "t7", "t2", "t5"), thesis))
state.thesis_answer(ReaderVerdict.yes())
state.order(Ordering(("t7", "t1", "t2", "t5")))
state.truths_answer(ReaderVerdict.yes())                               # agreement

change = state.start_outline()                 # p1..p4, one proof step per agreed truth
state.write_title(Segment(TITLE, promise))

question = state.log_question("Isn't cast iron a lot of work?")        # q1
effect = state.apply_ruling(
    Ruling(RulingKind.PLANNED, "The part on seasoning answers it.", question.id, part="p3")
)
state.write_segment(Segment("p3", "Seasoning is ...", ("t2",)))        # the first planned part

state.apply_ruling(Ruling.none())              # a consultation with no question
state.write_segment(Segment("p1", "A coating wears ...", ("t7",)))
# ... until no planned part remains after a consultation ...

state.add_conclusion(Segment(CONCLUSION, "Buy it once.", ("t1", "t2")))
state.draft_verdict(ReaderVerdict.yes())
state.hand_over()

render_article(state)                          # the Markdown
check_invariants(state)                        # () when Invariants 1 to 3 hold
```

Every operation takes a message of `persuasive.messages`, checks it against the state, and
either applies it or raises `StateError` and changes nothing. `StateError` is a `ValueError`;
`error.rule` is the requirement it breaks (`"WL-3"`, `"PI-1"`, ...), `error.message` says what
was wrong, and its text is `"<rule>: <message>"`. A model's output that raises it is a failed
request (PI-1): record a `retry` and ask again.

The messages already refuse what is wrong on its face (a ruling without a reason, a segment that
rests on no truth, a strengthen that names no earlier question). The state does not repeat those
checks. It makes the ones that need the run.

## What the state holds

All of these are read-only properties. Lists come back as tuples.

| Property | What it is |
|---|---|
| `project`, `parameters` | The project's content as it stood at the start (PJ-6) and the limits in force |
| `phase` | A `Phase`: `setup`, `thesis_negotiation`, `truth_negotiation`, `writing`, `paused`, `ending`, `revising`, `handed_over`, `stopped` (Figure 2) |
| `selection`, `promise` | The `Selection` (benefit, persona, promise), once made |
| `tried`, `untried` | Starting truths already tried, in the order drawn; the truths left to draw from, in project order |
| `starts`, `rounds` | Starts made; rounds used in the current negotiation (the thesis's, then the truths') |
| `starting_truth`, `thesis`, `selected` | The current start's starting truth, thesis and truths `S` |
| `start_over`, `can_start` | Whether the current start was abandoned; whether `begin_start` may be called. A start that is over with `can_start` false means *no agreement* (NG-7) |
| `agreement` | An `Agreement` (`start`, `thesis`, `truths` in proving order), once both negotiations ended in *yes* |
| `outline`, `pointer` | Every `Part`, written ones first; the number written |
| `written`, `planned`, `next_part` | The parts before the pointer, those after it, and the first planned one |
| `part(id)` | One part, or `None` |
| `title`, `body`, `conclusion` | The title's text; the body segments in written order and the conclusion, as `WrittenSegment` |
| `segment(part)` | The segment written from a part (`CONCLUSION` for the conclusion), or `None` |
| `used_truths` | The truths the body rests on, in order of first use: all a conclusion may rest on (EN-3) |
| `questions`, `question(id)`, `open_question` | The question log as `Question` entries; one entry; the one with no ruling yet |
| `answer_parts(question)` | The parts that answer a question: those its Accept created, or the one its Planned moved |
| `gaps` | The `Gap` entries, from rulings and from verdicts |
| `consultations`, `accepted`, `revisions`, `consulting` | The counters: consultations made, `x`, revision passes made, and whether the Reader is still consulted |
| `pause_due`, `strengthen_owed`, `reorderable` | What must or may happen next: a pause to answer; the parts one of which a strengthen must rewrite; the parts a reorder may rearrange |
| `verdicts`, `revising` | The draft verdicts so far; whether a revision pass is in progress |
| `to_dict()` | The whole state as JSON values. Two states with the same data behave the same from here on |
| `copy()` | A copy that changes independently: an operation on the copy never changes the state, and the other way round. The ending tries each Writer reply on one before applying it |

A `WrittenSegment` has `part`, `text`, `truths` (β, WL-5), `heading`, and its purpose (WL-6):
`origin` (`proof` or `answer`, the origin of its part; `None` for the conclusion) and `answers`,
the questions it was written to answer. An answer part answers the question it was created for.
A proof step that a Planned ruling moved up answers the question it was moved for, and keeps the
origin `proof`. A proof step nothing moved has no `answers`.

A `Question` has `id`, `text`, `asked_after` (the prefix length: how many body segments were
written when it was asked, so 0 is the consultation after the title), `ruling` (the `Ruling`, or
`None` while unruled), `strengthened`, and the shortcuts `kind`, `reason` and `earlier`.

## The operations

Each row gives the operation, what it does, and the record entry it is written as. The refusals
follow in the next section.

### Setup and negotiation

| Operation | What it does | Recorded as |
|---|---|---|
| `select(selection: Selection) -> None` | Fixes the benefit, the persona and the promise | `selection` |
| `begin_start(truth: str) -> int` | Begins a start from a starting truth, marks it tried, and returns the start's number | `draw` |
| `propose(proposal: Proposal) -> None` | Takes the Writer's truths `S` and thesis (NG-2) | `proposal` |
| `thesis_answer(verdict: ReaderVerdict) -> None` | One round of the thesis negotiation. After *yes* the truths are ordered; after *no* the Writer decides | `reader_answer` (thesis) |
| `decide(decision: NegotiationDecision) -> None` | Cases (a) and (b) replace `S` and the thesis; case (c) abandons the start (NG-4) | `decision` |
| `order(ordering: Ordering) -> None` | Takes `S` in proving order (NG-5) | `ordering` |
| `truths_answer(verdict: ReaderVerdict) -> Agreement \| None` | One round of the truth negotiation. *Yes* is agreement, which is returned | `reader_answer` (truths), then `agreement` |

The state counts rounds itself. A start is over (`start_over`) when the Writer decided case (c),
or when a negotiation used its last round without a *yes* (NG-6). After that last *no* the Writer's
`decide` or `order` is still accepted, since Algorithm 2 records it, but there is no further
round. The thesis negotiation and the truth negotiation each have `max_rounds` rounds.

### The writing loop

| Operation | What it does | Recorded as |
|---|---|---|
| `start_outline() -> OutlineChange` | Sets the outline: one proof step per agreed truth, in order, named `p1`, `p2`, ... (NG-8) | `outline_change` (`start`) |
| `write_title(segment: Segment) -> None` | Writes the title (part `TITLE`) | `segment` |
| `log_question(question: str \| ReaderQuestion) -> Question` | Logs the Reader's question at this consultation and names it `q1`, `q2`, ... | `reader_answer` (question) |
| `apply_ruling(ruling: Ruling) -> RulingEffect` | Applies one of the seven rulings (Table 7) | `ruling`, then the effect's entries |
| `strengthen_segment(rewrite: Rewrite) -> WrittenSegment` | After a Strengthen ruling: replaces, in its place, the segment that answered the earlier question (RU-3) | `rewrite` |
| `reorder_planned(order: Sequence[str], reason: str) -> OutlineChange` | After an accept: puts the planned parts that follow the new part in a new order (WL-8) | `outline_change` (`reorder`) |
| `resolve_pause(pause: Pause) -> PauseChoice` | Answers the pause (WL-10) and returns what the run does | `pause` |
| `stop_consulting() -> None` | Stops consulting after a fault at a consultation or a ruling (Table 11) | the `fault` entry |
| `write_segment(segment: Segment) -> WrittenSegment` | Writes one body segment from the first planned part and advances the pointer (WL-3) | `segment` |

One pass of the loop is: consult, rule, write. With a question: `log_question`, ask the Writer
for a ruling that names `question.id`, `apply_ruling`. With none: `apply_ruling(Ruling.none())`
and nothing is logged. Then `write_segment`, if a part is planned.

What `apply_ruling` does for each ruling:

| Ruling | Effect | `RulingEffect` |
|---|---|---|
| `none`, `repeat`, `reject` | Nothing changes | empty |
| `planned` | Moves the named planned part to directly after the pointer (RU-5) | `outline_change` (`move`), even when the part was already next |
| `accept` | Adds the new answer parts directly after the pointer, in the order given, and raises `accepted` by one (RU-6) | `outline_change` (`add`); `pause_due` when `accepted` reached a multiple of `pause_every` |
| `gap` | Records the question as a gap (RU-7) | `gap` |
| `strengthen` | Marks the earlier question as strengthened and leaves a rewrite owed | `rewrite`: the parts that answered it |

`RulingEffect.outline_change` and `.gap` have a `to_dict()` that is exactly the `data` of the
`outline_change` and `gap` entries, and `Agreement.to_dict()` is the `data` of the `agreement`
entry, so the record is written by passing them to `RecordWriter.append`.

Strengthen is two steps because it is two requests to the Writer. `apply_ruling` checks and
records the ruling, and `effect.rewrite` names the parts whose segment answered the earlier
question (one part, unless an accept added several). The Writer then rewrites one of them and
`strengthen_segment` puts the new text and truths in its place. Until then the run does not go on.

When `effect.pause_due` is true the run is `paused`: build a `Pause` with `x = state.accepted`
and call `resolve_pause`. *Continue* goes on consulting. *Wrap up*, which is also the outcome
when nobody chose, stops consulting: the planned parts are then written with no consultation.
*Stop* ends the run, and every later operation is refused.

### The ending

| Operation | What it does | Recorded as |
|---|---|---|
| `add_conclusion(segment: Segment) -> WrittenSegment` | Writes the conclusion (part `CONCLUSION`), placed last (EN-2, EN-3) | `segment` |
| `draft_verdict(verdict: ReaderVerdict) -> None` | Takes the Reader's verdict on the whole draft (EN-4), and ends the revision pass in progress | `reader_answer` (verdict) |
| `begin_revision() -> int` | Begins a revision pass after a *no* and returns its number (EN-5) | no entry of its own |
| `revise_segment(rewrite: Rewrite) -> WrittenSegment` | Replaces a body segment's or the conclusion's text in its place (EN-5) | `rewrite` |
| `add_verdict_gap(text: str) -> Gap` | Records a reason of the last *no* that no truth can address (EN-7) | `gap` (source `verdict`) |
| `hand_over() -> None` | Hands the draft to Editing. Nothing changes after it | `handover` |

A revision pass is `begin_revision`, any number of `revise_segment`, then `draft_verdict` again.
After `max_revisions` passes `begin_revision` is refused, and the run hands over whatever the
last verdict was (EN-6). A draft cut short by a fault is handed over as it stands, so
`hand_over` needs neither a conclusion nor a verdict, only one body segment.

## What is refused

A refused operation raises `StateError` and leaves the state exactly as it was.

| Rule | Refused |
|---|---|
| PI-1 | A truth, benefit, persona, part, question or segment that does not exist, wherever one is named |
| PI-1 | A proposal or a revised selection that does not contain the starting truth, or names another starting truth than the one drawn |
| PI-1 | A first ordering that is not a rearrangement of the selected truths. After a *no* to the truths an ordering may add or replace truths (NG-5), but must still contain the starting truth |
| PI-1 | A planned ruling that names a written part |
| PI-3 | A negotiation step out of turn; a second selection |
| NG-1, NG-6, NG-7 | A starting truth tried before; a new start while the current one can go on; a round beyond `max_rounds`; a start beyond `max_starts` |
| NG-8 | Any segment, question or outline before agreement; any negotiation step after it |
| WL-1 | A body segment or the conclusion before the title |
| WL-2 | While consulting: a segment or the conclusion written before the article so far had its consultation; a second consultation on the same text |
| WL-3 | A segment that names any part but the first planned one; a text with a blank line in it, or that begins with a list item |
| WL-4 | A reorder that names a written part. No operation reorders, removes or inserts between written parts |
| WL-7 | A segment with a heading where its part has none, or without one where it has; a rewrite that adds or drops a heading; a heading or title of more than one line, or with a `#` in front; a heading line inside the text |
| WL-8 | A reorder when the last ruling was not an accept, or after the next segment was written; an order that is not a rearrangement of `reorderable`, or that names the new part; no reason |
| WL-9 | A segment when no planned part remains; the conclusion while one does |
| WL-10 | A consultation, a ruling, a segment, the conclusion or the hand-over while a pause is due; an answer when none is due, or with the wrong `x` |
| WL-11 | A consultation or a ruling after the run stopped consulting; anything after *stop* |
| RU-1 | A ruling that does not name the question waiting for one; a second ruling on a question; *none* while a question waits; a *repeat* where *strengthen* applies |
| RU-3 | A strengthen whose earlier question was not ruled accept or planned, whose answer is not all written, or which was strengthened before; going on while its rewrite is owed; a rewrite of a part that did not answer the earlier question |
| RU-6 | An accept with more than `answers_per_question` parts |
| EN-2 | `add_conclusion` given a segment of any part but `CONCLUSION` |
| EN-3 | A conclusion that rests on a truth no body segment rests on; a revision that would leave it so, whether it changes the conclusion's truths or a body segment's |
| EN-4, EN-5 | A verdict before the conclusion, after a *yes*, or after a *no* with no revision pass since; a revision outside a pass; a pass without a *no* before it; any segment, question, ruling or second conclusion after the conclusion; a second title |
| EN-6 | A revision pass beyond `max_revisions` |
| EN-7 | A gap from a verdict when the last draft verdict is not *no* |
| HO-1 | Anything after the hand-over; a hand-over with no body segment |

Three of these are worth knowing before writing the loop:

- **The state enforces the order of Algorithm 3.** While the run is consulting, `write_segment`
  and `add_conclusion` are refused until the article so far has had its one consultation and,
  if there was a question, its ruling. In a test that only wants segments, call
  `apply_ruling(Ruling.none())` before each, or `stop_consulting()` once.
- **A segment is exactly one paragraph.** Its text may wrap over several lines, but has no blank
  line and no heading line in it, and does not begin with a list item, which the Segmenter would
  read as part of the paragraph before. The heading, if any, goes in `Segment.heading` as plain
  words on one line. This keeps one segment equal to one paragraph for the edit loop.
- **A heading belongs to the part.** A segment carries a heading exactly when its part has one
  (WL-7). The wording is the Writer's and need not match the part's. Only an accept's `NewPart`
  can give a part a heading, so a proof step never has one. The conclusion may have a heading or
  not, and a rewrite keeps what the segment had.

What the state does **not** check, because the specification leaves it to judgement: that a
text rests on its truths (Assumption 4), that the title states the promise (WL-1), that a
question is fundamental (RU-4), and that a segment's truths are those its part named. β may be
any truths of the project (WL-5).

## The invariants and the article

`check_invariants(state) -> tuple[str, ...]` tests Invariants 1 to 3 as far as a machine can and
returns one line per violation, each beginning with the invariant; `()` means they hold.

1. Honesty: every body segment and the conclusion has a set of truths that is not empty and
   names truths of the project, and the conclusion rests only on truths the body rests on (EN-3).
2. Written order: the written parts are a prefix of the outline, in written order.
3. One purpose: every body segment came from exactly one part and carries its origin.

A state changed only through its operations always passes. The function is a check on the
operations and on a state rebuilt from a record.

`render_article(state) -> str` gives the article so far as Markdown: the title as a `#` line,
each heading as a `##` line above its paragraph, the paragraphs, and the conclusion last, with
one blank line between blocks and a line ending at the end. Before the title it is empty. It is
the `text` of a question request (the article so far) and of a draft verdict request (the whole
draft).

## Replay

`replay(entries) -> Replay` rebuilds the state from a run's record alone, with no request to a
model (RC-4). `entries` is the entries in order, the `RecordContents` that `read_record` returns,
or the path of a record file.

```python
from shannon_writer.persuasive import read_record, replay

replayed = replay(read_record(run_folder / "record.jsonl"))
replayed.state                 # the RunState after the last entry
replayed.steps                 # one ReplayStep per entry: seq, kind, phase, outline, pointer,
replayed.after(31).article     #   article (as render_article gives it) and accepted
```

Each entry is applied to a new `RunState` as the operation it records, under the same rules as
the run:

| Entry | Applied as |
|---|---|
| `run_start` | `RunState(project, parameters)`, from the entry's `project` and `parameters` |
| `selection`, `proposal`, `decision`, `ordering` | `select`, `propose`, `decide`, `order` |
| `draw` | `begin_start(truth)`; the recorded `start` must be the start's number |
| `reader_answer` | By the kind of the request it refers to: `thesis_answer`, `truths_answer`, `log_question` (nothing for *none*), or `draft_verdict`. A verdict after the `handover` is the final verdict and changes nothing |
| `agreement` | Compared with the agreement rebuilt |
| `outline_change` | `start`: `start_outline()`. `reorder`: `reorder_planned` with the recorded order and reason. `add` and `move`: the change the ruling before it made. In each case the recorded data must equal the data rebuilt |
| `ruling` | `apply_ruling` |
| `segment` | `write_title`, `write_segment` or `add_conclusion`, by its part |
| `rewrite` | `strengthen_segment` or `revise_segment`, by its cause |
| `gap` | Source `ruling`: compared with the gap the ruling made. Source `verdict`: `add_verdict_gap` |
| `pause` | `resolve_pause` |
| `fault` | In the writing loop: `stop_consulting()` |
| `handover` | `hand_over()` |
| `reader_request`, `retry`, `redraft`, `edit_pass`, `run_end` | Nothing, except that a verdict request directly after a draft *no* begins a revision pass that rewrote nothing |

A revision pass has no entry of its own. Replay begins one at the first `rewrite` of cause
`revision` after a draft verdict of *no*, or at the next verdict request if no rewrite came.

`replay` raises `ReplayError` (`error.seq` and `error.kind` name the entry) when the record does
not begin with `run_start`, when an entry asks for a change the rules refuse, and when a
recorded outline, agreement or gap is not the one rebuilt. A record that replays is therefore one
in which the Controller did only what the recorded outputs, choices and draws allow (RL-5). It
does not compare the `text` of a Reader request with the article: each step carries the article,
so a conformance check can.
