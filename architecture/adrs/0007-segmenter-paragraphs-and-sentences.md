# 0007. Segmenter: blank-line paragraphs, list items as sentences, hand-written sentence rules

Status: accepted (2026-12-07)

## Context

The Segmenter (ME-1, `shannon_writer.core.segmenter`) turns a draft into the structure the edit
loop works on and writes a structure back out. It must be deterministic (GL-2).

The specification's Definition 1 says: split the work at its line breaks, drop empty lines, and
let each remaining line start a new paragraph unless it is indented or a list item. That reads
every line as a paragraph. Drafts from a model, and Markdown written by hand, are often wrapped
at a fixed width, so a single paragraph spans several lines. Read by Definition 1, each wrapped
line would become its own paragraph and every sentence that crosses a line break would be cut in
two. The task that built the Segmenter asked for Markdown's rule instead.

Three other points are left open by the specification: how a heading is recognised, how a list
item stays a list item when the structure is written back, and how sentences are split.

## Decision

1. **A paragraph is a block of lines separated by a blank line.** Lines inside a block are
   joined with one space, and every run of whitespace becomes one space. A Markdown heading line
   (`#` to `######`) is always a paragraph on its own. The rest of Definition 1 is kept: a block
   that begins with a list item or an indented line continues the body paragraph above it, even
   after a blank line, and the first paragraph is the title.
2. **Headings.** The title is paragraph zero, marked with `#` or not. After it, every `#` line
   is a heading, at any level. So that plain text works too, a one-line paragraph whose words are
   exactly an outline heading is a heading. Headings are compared with the outline's after
   whitespace is collapsed; otherwise the wording must match exactly. Every difference is raised
   in one `HeadingFault`: a missing or reworded title, a missing heading, an extra heading, a
   heading out of order, a repeated heading. Nothing is repaired.
3. **A list item is one sentence and keeps its marker** (`"- Buy milk."`, `"1. Call."`). The
   Structure has no field for "this sentence is a list item", and the marker in the text is what
   lets `render` write the list back so that it reads in again the same way. A line indented
   under an item continues that item; an unindented line after an item starts prose again.
   Scorers see the marker as part of the sentence, which costs nothing.
4. **The sentence rules are written by hand, in about forty lines, with no library.** A
   sentence ends at `.`, `!`, `?`, `...` or `…`, plus any closing quotes or brackets, when
   whitespace follows and the next word starts with a capital letter or a digit. A single period
   does not end a sentence after a short list of abbreviations that are never final (titles such
   as "Dr.", Latin such as "e.g.", month names), after "No.", "Fig.", "p." and the like when a
   number follows, after a single capital letter other than "I" (an initial), or after dotted
   capitals ("U.S.").
5. **`render`** writes `# title`, `## heading`, prose sentences joined by one space, each list
   item on its own line, and a blank line between paragraphs.

## Why

- Blank-line paragraphs are how Markdown, and the models that write it, mark paragraphs. Keeping
  the rest of Definition 1 keeps its intent: lists and indented text belong to the paragraph that
  introduces them.
- The hand-written rules were preferred to a rule-based library (pySBD was the candidate). The
  rules are short enough to read in one sitting, the tests pin every case the task names, nothing
  needs installing, and no library update can change how an old draft splits, which would break
  the replay check of GL-2. pySBD is no longer maintained and its rule set is far larger than
  this program needs.

## Consequences

- For any structure the Segmenter produced, `segment(render(s), outline) == s`, byte for byte.
- After editing, `render` still reads back with the same paragraphs and sentence texts, with
  sentence identifiers renumbered, except in two cases that no text can express: a body
  paragraph that starts with a list item directly after another body paragraph (Definition 1
  joins them), and a joined paragraph whose sentences split differently side by side (for
  example, a sentence with no end punctuation followed by another).
- The sentence rules accept known mistakes: a sentence that ends "plan B." or "the U.S." is
  joined to the next one, and a sentence that starts with a lower-case letter is joined to the
  one before. Fenced code blocks, tables and setext headings (`Title` over `=====`) are not
  given any special treatment.
- Changing the rules changes how existing drafts split. Any change must keep the tests passing
  and should be recorded here.

## Changed by ADR 0019

The sentence rules of point 4 now read Markdown emphasis and code. A sentence never ends inside
a pair of `**`, `__`, `*`, `_` or backticks; a closing marker may follow the end punctuation, as
a closing quote may; an enumerator at the start of a sentence ("1.", "2)", "a.", "**1.**") does
not end it; and a run-in label ("**1. Clean and dry.** Wash the pan.") stays with the sentence
it introduces. An unpaired marker is ordinary text. A live draft whose steps opened with
"**1. Clean and dry.**" had been cut after "**1.", and the pruned text kept a stray "**".
