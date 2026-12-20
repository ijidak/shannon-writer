# 0027. The writing loop of a persuasive run

Status: accepted (2026-12-20)

## Context

The persuasive writing flow specification (`system-design/persuasive-writing/`) gives the writing
loop as Algorithm 3: a title, then one consultation of the Reader, one ruling by the Writer and
one segment at a time, until a consultation leaves no planned part. The rules of the loop are
already enforced by the run state (ADR 0025), and the two roles already ask, retry and record
(ADR 0024). What was left is the part that asks the models: `shannon_writer.persuasive.loop`,
with its four prompt files. The specification says what each request must achieve and leaves how
it is asked, what the Writer is shown and what a reply looks like to the implementation. Those
choices are recorded here. None departs from the specification.

## Decision

- **A reply is applied to the state while it is being read.** `WriterRole.ask` asks again, with
  the reason, when its `read` function raises `BadReply`. Each `read` function of the loop builds
  the message and calls the state's operation, and turns a `StateError` into `BadReply`. A
  Planned ruling that names a written part, a segment with a blank line in it and a title of two
  lines are therefore failed requests like a reply that is not JSON (PI-1), the Writer is told
  the rule it broke, and the loop holds no rule twice. A refused operation changes nothing, so
  the next attempt starts from the same state.
- **The ruling reply walks the tests of Table 7 in their order.** RU-1 and RU-2 make the order
  normative: a repeat is tested first, then whether the question is fundamental, and only then
  what can answer it. A reply that held only the ruling would not show that the order was kept.
  So the reply has `same_as` (the earlier question, or empty), then `fundamental`, then the
  ruling and what it needs, in that order in the schema. A ruling that contradicts its own
  tests is refused: `same_as` set with a ruling other than strengthen or repeat, `fundamental`
  false with planned, accept or gap, `fundamental` true with reject. `fundamental` is not
  recorded on its own: the ruling implies it, and the reason says why.
- **The prompt states RU-4 in the specification's words**, then splits it into its three
  parts as questions about this reader. It tells the Writer that the test for reject is the only
  thing that limits the article's length, and that a question is not fundamental because it is
  easy to answer.
- **A repeat names the first asking.** If the Writer says a question is the same as one that
  was itself ruled strengthen or repeat, the reply is refused and the Writer is told to name
  the question that one named. Otherwise a third asking could name the second, a mere repeat,
  and be ruled repeat while the first asking's answer is written and was never strengthened,
  which Table 7 rules strengthen.
- **The question log shows what a repeat of each question would be ruled.** Given the earlier
  question, strengthen against repeat is mechanical (ADR 0025). Each entry of the log the Writer
  is shown carries `if_asked_again`: `strengthen` or `repeat`, with `answered_by`,
  `answer_written` and `strengthened` behind it. The Writer's judgement is whether the question
  is the same one. The state still checks the ruling.
- **The Writer is shown everything for a ruling (RL-3)**: the soul document, the promise, the
  thesis, every truth of the project marked with whether a written or a planned part uses it,
  the outline as its written and its planned parts, the question log, the article so far as the
  Reader read it, and the question. The written parts are listed in the order of the article's
  paragraphs, which is how a part is matched to its text.
- **A reorder after an accept comes in the same reply (WL-8).** The ruling reply may give a new
  order for the planned parts with a reason. A second request would add a Writer request per
  accept that Section 9.2 does not count. The order is checked before the ruling is applied,
  since an applied ruling cannot be taken back. It is recorded after the `add` and before any
  `pause`. An order that is the one the outline already has is not recorded.
- **The title request shows the promise and the soul document only.** WL-1 asks for a statement
  of the promise that makes no factual claim. The thesis is a factual claim and the truths are
  facts, so the Writer is not shown them here.
- **A segment is written from the truths it is shown, and names at least one truth of its
  part.** The segment request shows the part's truths, with the truths the article already rests
  on in case the paragraph refers back. A reply whose truths go beyond those is refused: each
  request is a new conversation, so the Writer cannot rest a claim on a statement it was not
  shown. A reply that names none of its part's truths is refused too, since the segment would
  not be written from its part. This is stricter than the state, which accepts any truths of the
  project (ADR 0025), and it is a rule of this driver, not of replay.
- **A strengthen may draw on any truth.** The strengthen request shows every truth of the
  project, both wordings of the question, the Writer's reason and the paragraph to rewrite.
  With `answers_per_question` above one it shows every paragraph of the answer and the reply
  names the one rewritten.
- **A heading is the part's unless the Writer rewords it.** A segment reply with no heading
  takes the heading its part carries, and a rewrite with none keeps the one the segment has. A
  heading given where the part has none is refused by the state (WL-7).
- **An empty string or an empty list stands for nothing in a reply.** The schemas have every
  key required and no nullable type, as the other schemas of the program do, so that the
  strictest providers accept them.
- **The pause is a callable.** `write_draft(..., ask_pause=...)` is called with the number of
  accepted questions and returns a `PauseChoice` (or its text), or `None` when the person gave
  no answer. A run with no `ask_pause` is unattended. With nobody to answer, the choice is
  *wrap up* (WL-10), and the `pause` entry is the Controller's. The wording put to a person is
  the caller's. An answer that is none of the three is the caller's error (`ValueError`).
- **Faults follow Table 11.** A Reader fault at a consultation, or a Writer fault at a ruling,
  ends consulting, and the planned parts that remain are written. A Writer fault at the title,
  a segment or a strengthened answer ends the writing: the result says so and the draft stands
  as it is. A strengthen whose rewrite fails is treated as a segment that could not be written,
  because the state does not go on while a rewrite is owed and the strengthen is already
  counted (ADR 0025). The loop calls `stop_consulting` after every fault, as replay does, so
  that a record replays to the state the run ended in.
- **Cancelling leaves no entry.** `should_cancel` is asked before every request to a model and
  before the pause. The loop returns at once; what is in the record is what happened.
- **The loop sets the starting outline.** `write_draft` calls `start_outline` if the outline is
  not set and writes its entry, whose ref is the `agreement` entry: given as `agreement_seq`,
  or looked up in the record.

## Consequences

- The worked example of Section 9.2 runs through the loop with scripted models and makes
  exactly the requests the specification counts for this phase: seven to the Reader and fourteen
  to the Writer (the title, six rulings, six segments and one rewrite).
- `LoopResult` tells the run what to do next. `finished` means the ending follows, and
  `run_ending` accepts the state, also when a fault ended consulting on the way and left a
  question unruled. `stopped` means the draft is delivered as it stands with no further stage.
  `writer_failed` means the run goes straight to the hand-over with the draft as it stands, or
  is Rejected if no body segment was written: parts are still planned or a rewrite is owed, so
  `run_ending` refuses that state. `cut_short` is true when a fault, a stop or a cancellation
  shortened the drafting.
- The quality of a ruling rests on `loop-ruling.md`. No test can show that a model rules well;
  the tests show that the prompt holds the tests in order with the specification's wording, and
  that a reply which contradicts itself is refused.
- A looser reading of a segment's truths is a change to `_read_segment` and to what the segment
  request shows.
