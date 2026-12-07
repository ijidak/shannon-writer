# 0002. Reader knowledge in the brief, and a "known" reason for noise

Status: accepted (2026-12-06)

## Context

The specification scores every sentence for *utility*: the information in it that is new to the
reader and advances the reader's goal, less the attention it costs (Section 2.2). "New to the
reader" is left to the Utility Scorer's judgement. The brief gives the scorer the reader's goal
and, optionally, a description of the reader (Section 4.1), but it has no place to say what the
reader already knows or what they are reading to find out.

Without that, a scorer can only guess. A sentence that explains what an invoice is carries
information, and it is on the subject, so it tends to be scored as signal. For a reader who runs
a business it is something they have known for years, and reading it costs them attention for
nothing.

The specification also limits why a sentence may score zero or less to two reasons (ME-3, and
the Utility response of Table 4): it is *irrelevant*, or it *repeats* an earlier sentence, which
the scorer names. Neither describes the sentence above. It is on the subject, so it is not
irrelevant, and it repeats nothing in the work.

The owner asked for both gaps to be closed. Each is a departure from the specification, so both
are recorded here.

## Decision

**1. The brief gains two fields.**

| Field | Holds |
|---|---|
| `reader_knows` | What the reader already knows before they start reading |
| `reader_wants` | What the reader wants to know as they read |

Both are free text, both are optional, and both are marked supplied or derived like every other
answer of the brief (PL-1). They are stored in `brief.toml` and in the run record, and they are
part of the brief every component is given. The specification's own optional description of the
reader stays, as the field `reader`.

**2. A sentence's reason gains a fourth value, `known`.**

| Reason | Utility | Meaning | In the specification |
|---|---|---|---|
| `signal` | above zero | Gives the reader something new toward their goal | yes |
| `irrelevant` | zero or less | Gives the reader nothing toward their goal | yes |
| `repeats` | zero or less | Repeats an earlier sentence of the work, which is named | yes |
| `known` | zero or less | States something the reader knew before reading the work | **no** |

A `known` sentence is noise. It names no other sentence, because what it repeats is in the
reader's head and not in the work.

## How the rest of the specification reads with these two changes

- **Section 2.2.** In `u(s) = g(s) - c(s)`, `g(s)` is the information that is new *to this
  reader*. `reader_knows` is the record of what is not new. `reader_wants` says which new
  information the reader is looking for. No formula changes.
- **PL-2.** The metric the Planner writes says that what the reader already knows does not
  count, and that what the reader wants to know is what does.
- **ME-2.** A utility score is conditional on the brief, so it is now also conditional on
  `reader_knows` and `reader_wants`.
- **ME-3.** A sentence that gives the reader nothing new toward the goal still scores at most
  zero and still says why. The scorer now has three reasons to choose from.
- **IF-1.** A response is rejected if its reason contradicts its score. `known` goes with a
  score of zero or less, exactly as `irrelevant` and `repeats` do. `UtilityScore.problems`
  implements the rule.
- **RS-2.** A `known` sentence is removed in the prune step. The one exception in RS-2 is for a
  sentence that repeats another which no longer precedes it. That exception does not apply to
  `known`, because reordering the work does not change what the reader knew beforehand.
- **Noise count, LP-1, FD-4.** A `known` sentence counts toward the noise count like any other
  noise sentence.
- **Conformance (Table 6, row ME-2 and ME-3).** "Every score of zero or less has a reason" is
  unchanged. A checker accepts `known` as one of the reasons.

Nothing else in the specification is affected. A brief with both fields empty behaves exactly
as the specification describes, and a scorer is then never given grounds to answer `known`.

## Reasons

- The harness exists to keep every stretch of a work delivering new, goal-relevant information.
  What counts as new depends on the reader, so the reader's knowledge has to be an input, not a
  guess made again by every scoring request.
- A separate reason keeps the record honest. If `known` sentences were recorded as `irrelevant`,
  a person reading the report could not tell "off the subject" from "on the subject but old
  news", and those call for different fixes to the brief or the draft.
- A separate reason also keeps RS-2 correct. Folding `known` into `repeats` would need a
  sentence to point at, and would wrongly make the sentence eligible for the reorder exception.
- Free text, not a list, because the Planner's interview asks each as one question and a person
  editing `brief.toml` should be able to answer in a sentence or a paragraph.

## Consequences

- `Brief` in `shannon_writer.core.brief` has `reader_knows` and `reader_wants`; `Reason` in
  `shannon_writer.core.structure` has `KNOWN`.
- The Planner's interview asks two more questions than PL-1 lists. PL-1's four answers are
  still the ones that must exist before drafting; these two may be left empty.
- A scorer that answers `known` when `reader_knows` is empty is not rejected by validation. It
  is a judgement like any other score.
- A run record written by this program can contain a reason the specification does not list. A
  checker built only from the specification would have to be told about `known`.
