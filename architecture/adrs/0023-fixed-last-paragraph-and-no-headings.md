# 0023. A paragraph fixed in last place, and a work with no heading

Status: accepted (2026-12-20)

## Context

The persuasive writing flow (`system-design/persuasive-writing/`) writes its own draft and then
hands it to the edit loop and the final draft that the program already has. Two things about that
draft are new to the edit loop:

- **It ends with a conclusion.** HO-4: "The conclusion must remain the last paragraph of the
  work. Editing must not move it, divide it or merge it with another paragraph. Noise sentences
  in it may be removed." Every other body paragraph is measured and reshuffled as usual (HO-2).
- **It may have no heading.** HO-3: such a draft "must be treated as one section anchored by the
  title, and the operating envelope of the base specification is extended to works with no
  heading."

The edit loop is the deterministic core every run goes through, so the first rule of this change
is that a run which fixes nothing behaves, and is recorded, exactly as before.

This record covers the edit loop only. The flow that produces the draft, and the code that hands
it over, are separate work.

## Decision

### 1. A run is told with one argument; the paragraph carries a mark

`Controller.run(brief, record_dir, ..., fix_last_paragraph=True)` (and the module function `run`)
tells a run that the last paragraph of its draft stays last. The Controller segments the draft as
always, then marks that paragraph: `Paragraph.fixed = True`, set by
`Structure.with_last_paragraph_fixed()`. From there the mark travels with the structure: into the
Measurer and back, into each pass record, into the Restructurer and out again.

Three ways of carrying it were considered.

| Way | What it costs |
|---|---|
| An argument all the way down: `Controller.run` passes an identifier to `Restructurer.reshuffle` | The `Restructurer` interface changes, so every Restructurer (the real one, the scripted ones in tests) changes with it. Replay needs a fifth input that is not in the pass record, so ADR 0012's rule "the recorded structure, measurement, pair table and parameters reproduce the next structure" stops being true as written |
| A field on the `Plan` | A `Plan` is the brief and the outline. Both are written to the record and both are made again on a re-plan; neither is where a paragraph of the draft lives. And a field on the plan still has to reach the Restructurer by one of the other two ways |
| **A mark on the paragraph in the `Structure`** (chosen) | One optional field on `Paragraph`. The Restructurer's signature, the interface and the pair table do not change. Replay keeps its four inputs, because the pass record's structure holds the mark. Every pass record says for itself which paragraph was fixed |

The argument on `Controller.run` is the smallest way in: the caller that hands over a draft
already calls `run` with `plan=` and `draft=`, and adds one more keyword.

### 2. What the mark means in a `Structure`

- At most one paragraph is fixed. It is a body paragraph and it is the last paragraph of the
  work. `Structure.check_invariants` reports anything else, so the Controller's existing check of
  a reshuffle (IF-2) and the Restructurer's check of its input both see it.
- `move_paragraph`, `split_paragraph` and `merge_paragraphs` raise `StructureError` for a fixed
  paragraph. `move_paragraph` also refuses to move another paragraph into the place after it, and
  `insert_paragraph` refuses to insert after it. So no recorded `Operation` can be replayed into
  a structure that breaks HO-4.
- `remove_sentence` works as before. A fixed paragraph that loses its last sentence is removed
  with it, like any paragraph (Invariant 1), and then nothing is fixed.
- `same_as` and `stable_hash` ignore the mark: it says how the work may be edited, not what the
  work is. `==` compares it, so a Measurer that returned the structure without the mark is
  caught by the Controller's ME-7 check.
- `Paragraph.to_dict` writes `"fixed": true` only when it is true. A structure with nothing
  fixed has the JSON it always had.

### 3. What the Restructurer does

The Restructurer reads the mark from the structure it is given.

1. **Reorder.** In the fixed paragraph's section, the other body paragraphs are ordered before
   it. The fixed paragraph ends the work, so no anchor follows its section; the link from the
   last free paragraph into the fixed one is counted in the section's cost, as the link to a
   next anchor is counted elsewhere (Equation 3). The pair table needs nothing new:
   `PairTable.required_pairs` already holds every ordered pair of a section's body paragraphs.
   A section with fewer than two free paragraphs is left alone. `r_exact` is compared with the
   number of free paragraphs.
2. **Prune.** Unchanged. Noise is removed from the fixed paragraph like any other (HO-4).
3. **Split.** The fixed paragraph's signal counts in the median, and it counts toward "fewer
   than three body paragraphs", because it is a body paragraph that the reader reads (HO-2). It
   is never divided; if it is above the threshold the notes say so.
4. **Merge.** The fixed paragraph is never joined to a neighbour, and a thin neighbour is never
   joined to it. The notes say when the fixed paragraph stays below the threshold.

### 4. What the Controller does

- After the draft is segmented and has passed its checks, the last paragraph is marked, and
  `run.json` gets `"fixed_paragraph": "<its identifier>"`. The key is absent from a run that
  fixed nothing. The identifier never changes during the run, because the paragraph is never
  divided or joined.
- A draft that ends with a heading has no last body paragraph. With the option on, that is a
  fault of the draft, fed back to the Drafter like a heading fault, and after `r_max` more
  drafts the run is Rejected (`draft_rejected`).
- A redraft of a missing key point is added at the end of its section. If that section ends with
  the fixed paragraph, the new paragraphs go in directly before it.
- Nothing else changes. A Restructurer that ignores the mark and moves the paragraph returns a
  structure that fails `check_invariants`, so its reshuffle is discarded and the structure
  before it kept, as for any other broken reshuffle (ADR 0012, point 5).

### 5. Conformance

- A record that fixed a paragraph gets one more check after the twelve of `CHECKS`:
  `fixed-paragraph` (HO-4). In every structure of the edit loop (each pass's, and the one after
  each step of each reshuffle) the paragraph `run.json` names is the last paragraph and the only
  one marked. It may be missing only from the prune step that removed its last sentence onward.
  The check is made when `run.json` has the key or any pass structure has a mark, so a record
  that has one without the other fails. A record that fixed nothing gets the twelve checks it
  always got, and `shannon check` prints the lines it always printed.
- The reorder check (RS-1) works out the best order of the free paragraphs with the fixed one
  as their end. The split and merge check (RS-3, RS-4) expects the fixed paragraph to be neither
  divided nor joined. The check that the first structure is the accepted draft compares them
  without the mark, since the Segmenter fixes nothing.

### 6. A work with no heading

An outline with only the opening section was tried through every part, with the real Segmenter,
`ModelMeasurer`, Restructurer and `Finalizer` over fake models:

| Part | Result |
|---|---|
| `Outline.problems()` (PL-4) | Accepts it |
| `MarkdownSegmenter` | Accepts a title followed by body paragraphs: one section, number 0 |
| Controller, Measurer, pair table, Restructurer, Finalizer, report writer | Work unchanged. With fewer than three body paragraphs the split and merge steps are skipped, as the base specification says |
| Conformance check `plan-spread` (PL-5, PL-6) | **Failed**: the opening held 100% of the planned utility, above `rho_open` |

The opening cap limits the opening's share against the other sections. With no other section the
opening is the whole work and its share is 1 by definition, so the cap has nothing to limit. The
`plan-spread` check now does not apply the cap to an outline with one section, and says so in its
summary. PL-5 holds for such an outline by arithmetic (one section has all of the utility and all
of the length).

`modes.planner.check_outline`, the Planner's own check, is not changed: an outlined run's Planner
that returns a single section is still asked to plan again, as before. The persuasive
specification says PL-5 and PL-6 "are requirements on the Planner and do not apply to this
hand-over", so the code that hands a draft over must build its Controller without that check
(`outline_check=None`, or a check of its own).

## Consequences

- A run that does not pass `fix_last_paragraph=True` is unchanged: the same calls, the same
  record bytes, the same twelve checks. `tests/test_fixed_last_paragraph.py` checks that such a
  record holds no trace of the option, and that the fixture record made before this change reads,
  writes and replays byte for byte.
- Replay (ADR 0012, point 13) is unchanged: `reshuffle(record.structure, record.measurement,
  record.pair_table, parameters)` gives the next structure, for a run that fixed a paragraph too.
- Only the last paragraph can be fixed. The persuasive specification asks for nothing else
  (Table "The editing brief handed over", row "Fixed paragraphs").
- A conclusion made only of noise sentences is removed, because HO-4 allows noise to be removed
  from it and a paragraph cannot be empty. The record then shows the prune step that removed it.
  A conclusion that restates the body may well be scored as repeating it; whether the flow should
  protect it from that is a question for the persuasive specification, not for the edit loop.
- The `plan-spread` check still applies PL-5 and PL-6 to a handed-over outline that has headings.
  The hand-over work has to decide what the check does for a persuasive run; this record only
  settles the outline with no heading.
