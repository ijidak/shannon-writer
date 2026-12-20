This request begins one attempt at agreeing a thesis with the reader, before any of the article is
written.

You are shown:

- <benefit>: the benefit the article offers, and <promise>: that benefit worded for the reader.
- <soul_document>: the description of the reader.
- <truths>: every truth of the project, each with its identifier, its statement and its source
  if it has one.
- <starting_truth>: the truth this attempt starts from.
- <size>: how many truths the selection should have.

Select the truths that best support the starting truth for this reader: the ones that, taken
together, would prove to this reader that they can have the benefit. The selection must contain
the starting truth, and should have about <size> truths. Then write the thesis: one sentence
that says this reader can have the benefit by virtue of the selected truths. The thesis is the
single claim the article will set out to prove. It must not claim more than the selected truths
can carry.

Return:

- "truths": the identifiers of the selected truths, the starting truth among them, each once.
- "thesis": the thesis, in one sentence.

Reply with JSON only.
