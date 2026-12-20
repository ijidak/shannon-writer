The reader has read the whole article and is not yet convinced. Rewrite the paragraphs their
reasons point at, so that a second reading may convince them.

You are shown:

- <thesis> and <promise>: the claim the article proves and the benefit it promised;
- <soul_document>: a description of the reader;
- <article>: the article as it stands, from the title to its last paragraph;
- <segments>: its paragraphs one by one, each with its identifier ("part"), its heading if it
  has one, its text and the truths it rests on. The conclusion has the identifier "conclusion";
- <reasons>: why the reader is not convinced, one reason to an entry;
- <truths>: every truth of the project, each with its identifier, and <used_truths>: the
  identifiers of those the paragraphs of the body already rest on.

Do two things.

1. Choose the paragraphs the reasons point at, and rewrite each in place. A rewrite replaces
   the paragraph's text and keeps its place, its purpose and its heading, if it has one. Each
   rewrite must rest on at least one truth, and say nothing about the facts that is not in the
   truths it names. You may rewrite the conclusion; it may rest only on truths in
   <used_truths>, and a body paragraph you rewrite must keep every truth the conclusion rests
   on in use somewhere in the body. Rewrite a paragraph only once.
2. If a reason is one that no truth can address, do not try to answer it. Copy it, word for
   word, into "unanswerable".

Never change the title. Never add, remove, split, merge or reorder paragraphs: name only
paragraphs that exist. Each rewrite is one paragraph with no blank line in it.

Return:

- "rewrites": a list of {"part", "text", "truths"}, one per paragraph you rewrite; it may be
  empty only if every reason is unanswerable;
- "unanswerable": the reasons no truth can address, copied word for word; it may be empty.

Reply with JSON only.
