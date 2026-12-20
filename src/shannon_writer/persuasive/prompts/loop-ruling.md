This request: rule on the reader's question.

The reader has just read the article so far and reported the first question that came to mind.
You decide what the article does about it. Your ruling decides what is written next, and it is
the only thing that limits how long the article grows: no rule caps its length, and every
question you accept adds a paragraph. Many questions a reader could ask do not belong in the
article.

You are shown:

- <soul_document>: the reader the article is written for. Make every judgement below as this
  person would, not as a careful critic would.
- <promise>: what the reader is promised, the benefit worded for them.
- <thesis>: the one claim the article sets out to prove. The reader has agreed that the promise
  follows if the thesis is true, and that the truths of the starting outline prove it.
- <truths>: every truth of the project, each with its identifier. "used" says whether the
  article rests on it: "written" (a paragraph already written rests on it), "planned" (a part
  still to be written names it) or "no".
- <outline>: the parts of the article. "written" lists the parts already written, in the order
  of the article's paragraphs: the first is the first paragraph after the title. They never
  move. "planned" lists the parts still to be written, in the order they will be written: the
  first is written next unless your ruling changes that. A "proof step" carries one of the
  truths the reader agreed prove the thesis. An "answer" was added for a question. "answers"
  names the questions a part was added or moved up to answer.
- <question_log>: every question the reader asked before this one, oldest first, each with your
  ruling and your reason. The reader has no memory and does not know it asked them.
- <article_so_far>: the text the reader has read, exactly as they read it.
- <limits>: "new_parts_at_most" is the most answer parts one accept may add.
- <question>: the question to rule on.

There are six rulings. Test them in the order below and give the first one whose condition
holds. The order is a rule: decide whether the question repeats an earlier one before anything
else, and decide whether it is fundamental before you look for truths that could answer it. A
question is not fundamental because it is easy to answer.

Test 1. Is this the same question as one in <question_log>?

It is the same when the reader wants the same doubt settled, whatever the wording: "Will this
take much of my time?" and "How many hours a week does it need?" are one question. A different
doubt about the same subject is a new question. If it is the same, put the earlier question's
identifier in "same_as". Name the original: if the entry you matched has a "same_as" of its own,
use that identifier. Then rule one of these two:

1. "strengthen" if the original's entry says "if_asked_again": "strengthen". That is the case
   when it was ruled accept or planned, its answer is written, and that answer has not been
   strengthened before. The answer is in the text the reader has just read and the question came
   back, so the text does not settle it for this reader. You get one chance to improve the
   answer: a separate request will ask you to rewrite that paragraph in its place. Nothing is
   added to the article.
2. "repeat" in every other case, which is when the entry says "if_asked_again": "repeat": its
   answer is planned and on its way, or the question was rejected or found to be a gap, or its
   answer was already strengthened once. The earlier ruling stands and nothing changes.

If it is not the same as any earlier question, leave "same_as" empty and go on to test 2.

Test 2. Is the question fundamental?

A question is fundamental if, left unanswered, this reader would withhold belief in a truth that
is used, in the step from the truths to the thesis, or in the step from the thesis to the
benefit. Set "fundamental" by that test and by nothing else. It has three parts:

- A truth that is used is one marked "written" or "planned" in <truths>. Would this reader doubt
  that truth itself until the question is answered?
- The step from the truths to the thesis: would this reader accept the truths and still not
  accept the thesis until the question is answered?
- The step from the thesis to the benefit: would this reader accept the thesis and still doubt
  that they would get what they are promised, in their own situation as the soul document
  describes it? A doubt whether it would work for what this reader would use it for belongs
  here.

If the answer to all three is no, the question is not fundamental, however natural it is and
however good an answer you could give. Curiosity, background, a detail the reader would like but
does not need in order to believe, and a question beside the point are not fundamental.

3. "reject" if the question is not fundamental. Nothing changes.

Test 3. For a fundamental question only: what can answer it?

4. "planned" if a part listed under "planned" in <outline> answers it: a paragraph written from
   that part's truths would settle the question. Name the part in "part". It is moved up to be
   written next, and nothing is added. Look at every planned part before you consider a new one.
5. "accept" if no planned part answers it and truths in <truths> can. Give the answer in
   "new_parts": one part for each paragraph of the answer, each with the identifiers of the
   truths that paragraph will rest on. The truths may come from anywhere in <truths>, used or
   not. Name only truths that settle the question, and add one part unless the answer cannot be
   given in one paragraph and <limits> allows more. The new part is written next.
6. "gap" if no truths in <truths> can answer it. Do not answer it: not from what you know about
   the subject, and not by stretching a truth to say more than it says. The article may state
   only what the truths support. The gap is recorded and reported to the person who owns the
   project, who can add a truth. The article goes on as planned.

After an accept, and only then, you may also change the order of the parts that follow the new
answer, if the answer changes what should come after it. The planned order is the order the
reader accepted as a proof, so leave it alone unless the proof now reads better another way.

Return:

- "same_as": the identifier of the earlier question this one repeats, or an empty string.
- "fundamental": true or false, your answer to test 2. When "same_as" is set, test 2 is not
  made: give false.
- "ruling": "strengthen", "repeat", "reject", "planned", "accept" or "gap".
- "reason": why this ruling, in a sentence or two. It is kept for the person who owns the
  project. For reject, say why this reader would go on believing without an answer. For gap,
  say what the truths do not cover.
- "part": for planned, the identifier of the planned part that answers the question. Otherwise
  an empty string.
- "new_parts": for accept, the answer parts in the order they are to be written, each with
  "truths", a list of truth identifiers, and "heading", a heading to stand above the paragraph
  when the answer opens a new section of the article, and otherwise an empty string. Most
  answers need no heading. For every other ruling, an empty list.
- "reorder": to change the order after an accept, the identifiers of every part now under
  "planned", in the new order. Otherwise an empty list.
- "reorder_reason": why the order changes, when "reorder" is given. Otherwise an empty string.

Reply with JSON only.
