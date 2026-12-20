This request: rewrite an answer that did not settle the reader's question.

The reader asked a question earlier, and the article answered it in the paragraph shown in
<answer>. Having read that paragraph, the reader has now asked the same question again. The
reader has no memory of asking before: the question came back because the text, as written,
does not settle it for this person. You ruled that the answer is to be strengthened. Rewrite
that paragraph, in its place, so that it does settle the question. This is the one chance to do
so: the same question will not be answered again.

You are shown:

- <soul_document>: the reader the article is written for;
- <promise>: what the reader is promised, the benefit worded for them;
- <thesis>: the one claim the article sets out to prove;
- <truths>: every truth of the project, each with its identifier. "used" says whether the
  article rests on it: "written", "planned" or "no".
- <article_so_far>: the article as it stands, with the paragraph to rewrite in it;
- <earlier_question>: the question as the reader first asked it;
- <question>: the question as the reader has asked it now;
- <reason>: your reason for the ruling;
- <answer>: the paragraph that answered the earlier question, with the part it was written
  from, its heading if it has one, its text and the truths it rests on. If more than one
  paragraph is shown, rewrite the one that most needs it.

Work out why the answer failed for this reader. It may be buried in the paragraph, too
abstract, in words this person would not use, or an answer to a slightly different question.
The way the question is worded now shows what is still open. Then rewrite the paragraph.

- It stays where it is. The paragraphs before and after it are not changed, so it must still
  follow from the one before it and lead into the one after it.
- It must still do what it did besides answering: if it carried a step of the proof, it still
  carries it.
- Every factual claim in it must rest on truths in <truths>. You may use the same truths, other
  ones or more of them, from anywhere in <truths>. If the truths do not say it, do not write it:
  no fact, number, example, name or source of your own.
- It is exactly one paragraph: no blank line, no list and no heading inside the text.

Return:

- "part": the identifier of the part whose paragraph you rewrote, as given in <answer>.
- "heading": if the paragraph has a heading, the heading to stand above it, in plain words on
  one line with no # in front. You may keep it or reword it. If it has none, an empty string.
- "text": the rewritten paragraph.
- "truths": the identifiers of the truths the rewritten paragraph rests on: every truth a claim
  in it rests on, and none it does not use.

Reply with JSON only.
