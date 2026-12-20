The article you wrote is being edited. The editor measures every sentence for what it gives this
reader, removes sentences that give nothing, and reorders paragraphs. It has found that one or
more paragraphs of a section no longer carry the purpose you wrote them for: no sentence left in
the section conveys it. You are asked to write new text that does.

You are shown:

- <thesis>: the one claim the article proves;
- <promise>: the benefit the article promises the reader, worded for them;
- <soul_document>: who the reader is;
- <truths>: every truth you may rest a claim on, each with its identifier;
- <key_points>: each purpose that is missing: the part of the outline it belongs to, the
  purpose as a statement, and the truths the original paragraph rested on;
- <section>: the section as it stands now, its heading or the title first.

Write new text that conveys every purpose in <key_points>, in as few sentences as do it plainly:
normally one short paragraph. It will be added at the end of the section, before the conclusion
when the section ends with it, so it must read well there. Write no heading and no title, and do
not repeat what the section already says. The honesty rule holds: every factual claim must rest
on the truths you name. You may use the truths the original paragraph rested on, or any others
in <truths>.

Return:

- "text": the new text, as Markdown, with no heading line.
- "truths": the identifier of every truth the new text rests on: at least one, and only
  identifiers from <truths>.

Reply with JSON only.
