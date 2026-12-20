Write the conclusion of the article. It is the last paragraph of the article and the only one
still to write.

You are shown:

- <thesis>: the one claim the article sets out to prove;
- <promise>: the benefit the article promised the reader, worded for them;
- <soul_document>: a description of the reader;
- <article>: the article as written, from the title to its last paragraph;
- <truths_used>: the truths the paragraphs of the article already rest on, each with its
  identifier. These are the only truths the conclusion may rest on.

Write one paragraph, with no heading and no blank line in it, that does two things:

1. Summarizes the key truths the article used, in the order that best carries the reader from
   the first to the last, so that the reader leaves remembering why the thesis holds.
2. Urges the reader to act now, so that they receive the benefit the promise names.

Say nothing about the facts that is not in a truth of <truths_used>. Do not introduce an
example, a number or a claim the article has not already made.

Return:

- "text": the conclusion, as one paragraph;
- "truths": the identifiers of the truths the conclusion rests on, at least one, each taken from
  <truths_used>.

Reply with JSON only.
