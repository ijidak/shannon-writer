# 0019. Markdown emphasis in sentences, and a reorder margin

Status: accepted (2026-12-07)

## Context

Two real runs of `shannon run` on the same made-up brief (a 300-word how-to on seasoning a
cast-iron pan, with three numbered steps) both ended Converged and passed `shannon check`, but
each delivered a text with a visible defect.

1. **Mangled emphasis.** The draft opened each step with a bold run-in label: "**1. Clean and
   dry.** Wash the new pan once with soap and water." The Segmenter (ADR 0007) ended a sentence
   at any full stop followed by a space and a capital or digit, so it cut this into "**1." and
   "Clean and dry.** Wash the new pan once...". The first was scored as noise and pruned, and the
   final text read "Clean and dry.** Wash the new pan...", with a stray closing marker.
2. **A reorder on a difference too small to mean anything.** In the other run a paragraph was
   divided in pass 1, and in pass 2 the reorder step swapped its two halves because the section's
   cost fell from 1.8 to 1.7. The final text says "After the hour, turn the oven off..." one
   paragraph before "Third, bake the pan upside down at 230 C for one hour." Disjointedness
   scores come in steps of 0.1, and in our live tests the same link scored by the same model on
   two runs, or by two models, has differed by 0.1 to 0.3. A fall of 0.1 across a whole section
   is within the scorer's disagreement with itself (IF-5), so the reorder acted on noise.

The specification's Algorithm 3 (step 1, RS-1) adopts any order that "costs less", and Table 2
has no value for how much less.

## Decision

### Markdown emphasis in the Segmenter

`split_sentences` (`shannon_writer.core.segmenter`) now reads Markdown emphasis and code:

1. **A sentence never ends inside a pair of markers.** Text between a pair of `**` or `__`
   (bold), `*` or `_` (italic), or backticks (code) stays in one sentence, so the opening and
   the closing marker always end up in the same sentence. A full stop inside the pair does not
   end the sentence there. Pairs are found roughly as CommonMark finds them: a code span is a run
   of backticks closed by the next run of the same length; an emphasis marker can open when the
   character after it is not a space and can close in the mirror case; `_` inside a word
   (`snake_case`) does neither; a closing run pairs with the nearest open run of the same
   character and length.
2. **A closing marker may follow the end punctuation**, as a closing quote may: "It was *done.*
   Then it cooled." is two sentences.
3. **An enumerator at the start of a sentence does not end it**: "1.", "2)", "a.", "iv.", with or
   without emphasis around it ("**1.**"). A sentence may also start with a lower-case
   enumerator ("b) Dry it."), which the capital-letter rule would otherwise join to the one
   before.
4. **A run-in label stays with the sentence it introduces.** When everything a sentence holds so
   far is one emphasis span, or an enumerator and then one emphasis span, the end punctuation
   inside or just before its closing marker does not end the sentence. "**Clean and dry.** Wash
   the new pan once." and "**1. Clean and dry.** Wash the new pan once." are each one sentence.
   If that sentence is pruned, its label goes with it.
5. **An unpaired marker is ordinary text.** "**Clean and dry. Wash the pan." splits as before;
   an unclosed marker never swallows the rest of the paragraph. A marker after a backslash is
   also ordinary text.

`render` is unchanged, and segmenting what `render` wrote still gives the same structure.

### The Drafter is told to write plain paragraphs

`drafter-draft.md` and `drafter-revise.md` now say: write the body as plain paragraphs of
sentences; do not open a paragraph with a bold or italic run-in label or with a number; say the
order in words where it matters; use a Markdown list only where the form calls for one. The
Segmenter fix is still needed, because a user's own text and other models use emphasis.

### The reorder margin `eps_r`, an addition to Table 2

1. **One new tuning value, `eps_r`**, the smallest fall in a section's cost (Equation 3) that
   justifies reordering it. The reorder step adopts a new order for a section only if its cost
   falls by **more than** `eps_r`. A fall of exactly `eps_r` (to within the 1e-9 tolerance of
   ADR 0008) is not enough.
2. **The default is 0.3**, three steps of the disjointedness scale and the top of the variation
   we measured for one link. **`eps_r = 0` restores the specification's rule exactly**: adopt
   any order that costs less, keep the current one on a tie.
3. **It is a parameter like the others**: `Parameters.eps_r` in `core.parameters`,
   `parameters.eps_r` in the settings file, `SHANNON_PARAM_EPS_R` in the environment, a row in
   the settings reference (`docs/settings.md`), and recorded in each run's `parameters.json`. It must not be
   negative.
4. **A reorder the margin holds back is not an operation.** The pass's notes say so, one line
   per section, with the order and the cost it would have reached: "Section 2: kept its order;
   reordering to p5, p6, p7.2, p7.1 would lower its cost only from 1.8 to 1.7, by 0.1, not more
   than the reorder margin eps_r = 0.3."
5. **The margin applies to every section**, solved exactly (Held-Karp) or by local search. The
   best order is still the one computed; the margin only decides whether to adopt it. If the
   best order does not clear the margin, no order does.

### `shannon check` agrees

The RS-1 check (ADR 0015) now reads: no section's cost rose; a section that was reordered had a
cost that fell by more than `eps_r`; a section of at most `r_exact` paragraphs that was reordered
went to its best order; and one that kept its order did so because the best order is cheaper by
`eps_r` or less. The summary names the sections the margin held back. The check uses the `eps_r`
recorded with the run. A record made before this change has no `eps_r` in `parameters.json`; it
was made without a margin, so `Parameters.from_record` (used by `RunRecord.load`) gives it 0,
not the default, and it is checked, and replayed (GL-2), by the rule it was made under.

## This departs from the letter of the specification

RS-1 says "for a section of at most `r_exact` body paragraphs the chosen order must be the one
with the lowest total", and Algorithm 3 adopts the order whenever it "costs less". With the
default margin, a small section keeps its order when the lowest order is cheaper by 0.3 or less.
Proposition 3 still holds in its first part (step 1 never raises J); its second part holds only
when `eps_r` is 0. The reason is IF-5: the specification already asks that the stability
tolerances be set no tighter than the scorer's own variation, and the same reasoning applies to
the decision to reorder. A reorder driven by noise moves text against the writer's order for no
real gain, and the next pass may move it back. Setting `eps_r = 0` gives the specification's
behaviour exactly.

## Consequences

- The specification's worked example (Section 9.2) is reproduced exactly with the default: its
  section 1 falls from 3.0 to 1.9, by 1.1.
- Fewer reorders: a section must be clearly better in a new order to be moved. A section whose
  best order is only slightly better stays as the writer wrote it, and the notes say what was
  declined.
- A Controller test and a conformance test that build a cycle from a 0.2 flip in the scripted
  links now set `eps_r = 0`, the rule they were written for.
- **Records made before this change and the RS-5 check.** RS-5 segments the accepted draft
  again with the current Segmenter and compares it with the first pass. A draft that used
  emphasis or enumerators across a sentence end now splits differently, so an older record of
  such a draft fails RS-5 (the record of defect 1 above is one). Records without such Markdown
  are unaffected. There is no Segmenter version in the record to tell the two apart.
- The sentence rules still accept the mistakes ADR 0007 lists. A whole sentence in emphasis
  followed by another ("*It is hot.* Wait.") is read as a run-in label and joined to the next
  one. Emphasis that CommonMark pairs by its "rule of three" (for example `***a** b*`) is not
  paired here and is read as ordinary text.
