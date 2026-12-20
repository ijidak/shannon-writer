# 0025. The state of a persuasive run and the rules for changing it

Status: accepted (2026-12-20)

## Context

The persuasive writing flow specification (`system-design/persuasive-writing/`) lists what the
Controller holds (Section 4.2), five invariants, the seven rulings (Table 7) and the checks of
PI-1. It says that only the Controller changes the state and that, given the recorded outputs,
the Controller is deterministic (RL-5). Three parts of the flow call a model and are written
separately: the negotiation, the writing loop and the ending. If each enforced the rules it
touches, the same rule would be written three times and could differ.

So the rules live in one module with no model in it, `shannon_writer.persuasive.state`, and the
three parts drive it. The specification leaves several points open that this module has to
settle. They are recorded here. `docs/persuasive-state.md` is the reference for the operations.

## Decision

- **One mutable `RunState`, changed only through operations that take the messages.** Each
  operation checks its input against the state and either applies it or raises `StateError`,
  which names the requirement it breaks, and changes nothing. The messages keep the checks that
  need no state (ADR 0022); the state adds those that do, and repeats none.
- **The state enforces the order of Algorithms 2 and 3, not only the shape of each change.**
  A negotiation step out of turn is refused, the state counts the rounds and the starts, and
  while the run is consulting a segment is refused until the article so far has had its one
  consultation and, if there was a question, its ruling (WL-2). The specification states these
  as requirements on the run; enforcing them here means a driver cannot skip a consultation by
  mistake, and replay checks them for free. A fault at a consultation or a ruling calls
  `stop_consulting`, after which segments need no consultation (Table 11).
- **A question is logged before it is ruled on.** `log_question` names it `q1`, `q2`, ... and
  records the prefix length; `apply_ruling` must name the question that waits. A consultation
  with no question logs nothing and applies `Ruling.none()`. One operation is one record entry.
- **Strengthen is two operations**, because it is two requests to the Writer. `apply_ruling`
  checks the ruling and marks the earlier question as strengthened; `strengthen_segment` then
  replaces the segment. Until it does, the run does not go on. A strengthen is counted when it
  is ruled, so a rewrite that fails for good is not a second chance.
- **What "the answer is written" means.** A question ruled Accept is answered by the parts that
  accept created; one ruled Planned, by the part that ruling moved. The answer is written when
  all of those parts are. With `answers_per_question` above one, a repeat that arrives while a
  later part of the answer is still planned is ruled Repeat, and a strengthen rewrites one of
  the answer's segments, which the rewrite names.
- **A Repeat is refused where Strengthen applies.** Table 7 is tested in order (RU-1), and given
  the earlier question the Writer names, whether Strengthen applies is mechanical: the earlier
  question was ruled Accept or Planned, its answer is written, and it was not strengthened
  before. The specification's own conformance table does not check this; the state does.
- **A segment's purpose is its part's origin, plus the questions it answers.** A proof step that
  a Planned ruling moved up keeps the origin `proof` (Definition 5, Invariant 3), and the
  segment written from it also records the question it was moved for. This is what lets the
  worked example say that three segments answer the question asked just before them.
- **A segment's truths may be any truths of the project.** WL-5 asks for a set that is not empty
  and lies within the project's truths, and the conformance table checks no more. The state does
  not require them to be the truths its part named: that would refuse runs the specification
  accepts.
- **One segment is one paragraph, checked as the Segmenter would read it.** A text with a blank
  line or a Markdown heading line in it, or that begins with a list item, is refused, because the
  Segmenter (ADR 0007) would read it as more or less than one body paragraph. The heading is
  given apart from the text, as plain words on one line.
- **A segment has a heading exactly when its part has one** (WL-7; Table 9 says "with a heading
  if the part has one"). The wording is the Writer's. Only an accept's `NewPart` gives a part a
  heading, so with the messages as they are a proof step has none. A rewrite keeps what the
  segment had, since a revision pass must not change the draft's sections.
- **EN-3 is kept through revisions.** A revision is refused if it would leave the conclusion
  resting on a truth no body segment rests on, whether it changes the conclusion's truths or
  drops the truth from the only body segment that had it.
- **A revision pass is explicit in the state and implicit in the record.** `begin_revision`
  counts passes and is refused after `max_revisions`; the record has no entry for it, so replay
  begins a pass at the first revision rewrite after a draft *no*, or at the next verdict request.
- **A reorder (WL-8) is allowed from an accept until the next segment is written**, covers only
  the planned parts after the accept's new parts, and needs the Writer's reason.
- **The hand-over closes the state.** After `hand_over`, and after *stop* at the pause, every
  operation is refused. A hand-over needs one body segment and nothing else, because a draft cut
  short by a fault is handed over as it stands.
- **Replay is the same operations under the same rules.** `replay` applies each entry of a
  record to a new state as the operation it records, and raises `ReplayError` naming the entry
  when a rule refuses it or when a recorded outline, agreement or gap differs from the one
  rebuilt. It does not compare a Reader request's text with the article, and it does not require
  that every effect has its entry: those are for the conformance checks, which get the article
  after every entry from the result.

## Consequences

- The negotiation, the writing loop and the ending hold no rule of their own. They ask a model,
  build a message, call an operation, and on `StateError` treat the output as a failed request.
- A driver that departs from the order of the algorithms fails at once, in its own tests, with
  the requirement named.
- A stricter or looser reading of an open point (headings on proof steps, Repeat against
  Strengthen, a segment's truths against its part's) is a change in one place.
- The state is not safe to share between threads, and is not saved: a run rebuilds it from the
  record if it ever needs to.
