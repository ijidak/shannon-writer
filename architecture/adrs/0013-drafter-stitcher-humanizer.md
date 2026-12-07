# 0013. The Drafter, the Stitcher, the Humanizer and finalization

Status: accepted (2026-12-07)

## Context

The Drafter writes the first draft and the redrafts (Section 5.2, DR-1, DR-2, Table 5). The
Stitcher and the Humanizer turn the edited structure back into prose, and the final check decides
whether their text may be delivered (Section 5.6, FD-1 to FD-4). The specification says what each
must preserve but not how a generating model is held to it. The Segmenter (ADR 0007) has two
known limits that matter here: a joined paragraph can split differently once its sentences sit
side by side, and a body paragraph that starts with a list item directly after another body
paragraph reads back as part of that paragraph.

## Decision

1. **The Drafter streams plain Markdown.** `ModelDrafter.draft` asks for the whole piece in one
   pass, with the title as `# ` and each heading as `## `, copied from the outline, and passes
   every streamed piece to the `on_text` callback it was built with. It does not check its own
   headings: the Segmenter does, and the caller passes the `HeadingFault` lines back as
   `feedback`, which go into the prompt in a marked `<draft_problems>` block. One pair of code
   fences around the reply is removed. An empty reply is asked for again up to `t_max` times.
   The output limit, when not given, is worked out from the outline's length budget.
2. **A redraft has its heading lines removed.** The paragraphs go under an existing heading, so a
   heading line in the reply would create a heading fault. Removing a heading line removes no
   content a sentence carried.
3. **The Stitcher and the Humanizer work paragraph by paragraph.** The model returns JSON, one
   text per body paragraph, keyed by paragraph identifier; the code puts the Markdown together
   and copies the title and headings from the structure (Stitcher) or from the text it was given
   (Humanizer). So a model cannot add, drop, merge or reorder a paragraph, or change a heading
   (FD-1, FD-3). Each text is checked before use: present, not empty, no `#` line, not just the
   words of a heading, and starting with a list item exactly when the paragraph did. Blank lines
   inside a paragraph are closed up. A reply that fails is asked for again with the reason, up to
   `t_max` times, then `WritingFault`. The whole work goes in one request, because a seam can only
   be seen with the paragraphs around it.
4. **The Humanizer finds paragraphs by blank lines** (`split_blocks`), with `#` lines always on
   their own and the first block taken as the title, and numbers them `p0`, `p1`, ... by
   position. It has no outline, and its input is the Stitcher's output, which is written that
   way. A text with no body paragraph is returned without a model call.
5. **The patterns are a file.** `prompts/humanizer-patterns.md` is filled into the Humanizer's
   prompt at `$patterns`. A user edits it there, or puts an edited copy in `prompts_dir`.
6. **The final check runs in two parts.** `structural_faults` (no model) segments the text and
   compares the title and headings and the number of paragraphs with the edited structure; if it
   fails, nothing is measured. `measured_faults` compares the one measurement with the edited
   structure's: total signal at least `(1 - eps_f)` times, mean disjointedness at most `eps_f`
   above, noise at most `nu_max`. `final_check` runs both. Each failure is one plain line, and
   those lines are the Humanizer's feedback on the next attempt.
7. **Finalization is one callable for the Controller.** `Finalizer(stitcher, humanizer,
   segmenter, measurer, parameters)` is called with the edited structure, its measurement, the
   brief and the outline, and returns `FinalDraft(text, measurement, notes)`, a named tuple, so it
   unpacks as a plain `(str, Measurement, tuple[str, ...])`. It makes at most `t_max + 1`
   humanizing attempts (the first and `t_max` retries). A `WritingFault` from the Humanizer, or a
   `ScoringFault` while checking an attempt, counts as a failed attempt and is noted. Every
   failed attempt is noted; the notes are empty when the first attempt passes.
8. **The fallback is measured once.** When no attempt passes, the stitched text is delivered with
   a note (Table 5). It is measured so the report has the final text's scores; if it too falls
   outside the tolerance, that is noted as well.

## Departures from the specification

Two cases the specification does not cover, where the edited structure written out as it stands
(`Segmenter.render`) takes the place of the stitched text:

- **The Stitcher fails, or its text does not keep the paragraphs and headings.** Delivering that
  text would break FD-1 or PL-3. The rendered structure is humanized instead, and is the
  fallback. Its measurement is the edited structure's, already taken, so it is not measured
  again.
- **The stitched text cannot be measured** when it is about to be delivered. The rendered
  structure is delivered with the edited structure's measurement.

Both are noted. In both, the delivered text is the edited work's own sentences, which meet FD-1
and FD-2 by construction.

## Consequences

- Neither the Stitcher nor the Humanizer can change the paragraphing, so the paragraph-count
  check fails only on the Segmenter's known limits or a model that ignores the list-item rule.
- The Stitcher's and Humanizer's output cost is about the length of the work plus JSON overhead;
  the output limit is set from the word count.
- The prompts are files in `modes/prompts/` (`drafter-draft.md`, `drafter-redraft.md`,
  `stitcher.md`, `humanizer.md`, `humanizer-patterns.md`). The helpers for prompt files, marked
  material and checked JSON replies moved from `planner.py` to `modes/_prompting.py`, so the
  Planner and these components share one copy.
- Streaming is offered by the Drafter only. The Stitcher and Humanizer reply in JSON, which is
  not worth showing as it arrives.
