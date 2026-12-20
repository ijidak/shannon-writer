This request: write the next paragraph of the article.

You are shown:

- <soul_document>: the reader the article is written for;
- <promise>: what the reader is promised, the benefit worded for them;
- <thesis>: the one claim the article sets out to prove;
- <article_so_far>: the article as it stands. Your paragraph comes directly after its last line.
- <part>: what this paragraph is for. "purpose" is "proof step" when it carries one step of the
  proof of the thesis, and "answer" when it was added for a question. "answers" lists the
  questions the reader asked that this paragraph has to settle, and is empty when there is
  none. "heading" is the heading the part carries, or an empty string.
- <truths>: the truths this paragraph is written from, each with its identifier;
- <earlier_truths>: truths the article already rests on, in case the paragraph has to refer
  back to one of them.

Write one paragraph that continues the article.

- If "answers" names a question, answer it, plainly and early in the paragraph, in terms this
  reader would accept. Do not repeat the question.
- If "purpose" is "proof step", make the reader accept what the truths in <truths> say, and let
  them see how it bears on the thesis.
- Every factual claim in the paragraph must rest on the truths in <truths>, or on a truth in
  <earlier_truths> when you refer back. If the truths do not say it, do not write it: no fact,
  number, example, name or source of your own, however sure you are of it. You may address the
  reader, ask a question and make a transition.
- Write it for this reader, in words they would use, and connect it to the paragraph before.
- Do not say again what the article has already said, do not announce what comes later, and do
  not sum up or urge the reader to act: the conclusion is written after the last paragraph.
- It is exactly one paragraph: no blank line, no list and no heading inside the text. It has no
  length limit. Make it as long as the point needs and no longer.

Return:

- "heading": if "heading" in <part> is not empty, the heading to stand above this paragraph, in
  plain words on one line with no # in front. You may reword it. If the part has no heading,
  an empty string.
- "text": the paragraph.
- "truths": the identifiers of the truths the paragraph rests on: every truth a claim in it
  rests on, and none it does not use. At least one must be a truth of <truths>.

Reply with JSON only.
