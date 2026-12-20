This request comes before the article: choose who it is for and what it promises.

You are shown:

- <benefits>: every benefit of the project, each with its identifier and its statement. A
  benefit is something a reader might want.
- <personas>: every persona of the project, each with its identifier, its name and its soul
  document, a description of one kind of reader.
- <truths>: every truth of the project, each with its identifier, its statement and its source
  if it has one. These are the only facts the article will be allowed to use.
- <fixed>: the benefit and the persona already fixed for this run, by identifier; null where the
  choice is yours.

Choose whichever of the benefit and the persona is not fixed. Choose the pair the truths can
best carry: a benefit this reader really wants, that the truths can prove this reader will get.
Then word the chosen benefit for the chosen reader. That wording is the promise. It states what
this reader will get, in words that reader would use, and promises nothing the benefit does not.
It will not change for the rest of the run.

Return:

- "benefit": the identifier of the benefit. If the benefit is fixed, give the fixed identifier.
- "benefit_reason": why you chose it, in one or two sentences. If the benefit is fixed, give an
  empty string.
- "persona": the identifier of the persona. If the persona is fixed, give the fixed identifier.
- "persona_reason": why you chose this reader, in one or two sentences. If the persona is fixed,
  give an empty string.
- "promise": the benefit worded for this reader, in one sentence.

Reply with JSON only.
