# A persuasive run, step by step

This page follows one persuasive run from the project to the finished article and its report. It uses
the example project [`examples/persuasive-cast-iron`](../examples/persuasive-cast-iron/README.md) and
the specification's worked example (Section 9.2, Table 13). It is the persuasive counterpart of
[`walkthrough.md`](walkthrough.md), which follows an outlined run.

**This transcript is illustrative. It was not produced by a real model run.** No real run has been
made yet. Both models were replaced by scripted stand-ins that give the answers of the worked
example, over a copy of the example project. So:

- **What the program printed is real.** The progress lines, the record, the checks and the layout
  of the report are what `shannon` printed for that run. A test, `tests/test_docs_persuasive.py`,
  makes the same run again and fails if a quoted block drifts from what the program prints.
- **What the models said is made up.** The Reader's questions, the Writer's rulings and reasons,
  and the text of the article were written by hand to follow the worked example. A real Reader
  will ask other questions, a real Writer will rule on them differently, and a real article will
  read better and run to a different length.
- **Some numbers mean nothing.** The scores of the edit loop come from a scripted scorer, so
  its "mean disjointedness 0.39" says nothing about the article. The report's model rows read
  `fake-writer (fake)`; in a real run they name your provider and model.

In the quotes below, the project folder is shown as `/home/you/cast-iron`, and the date and time
column of `shannon record` is left out. Nothing else is changed. A line of `...` marks lines left out.

## The setup

The project is the example, copied so that the run can write into it:

```bash
cp -r examples/persuasive-cast-iron ~/cast-iron
cd ~/cast-iron
```

The project holds 25 truths, 3 benefits and 2 personas, and sets no defaults. So the Writer will
choose the persona and the benefit, and the program will draw the starting truth. To make the
run follow the worked example, the scripted Writer chooses benefit B1 ("Stop replacing frying
pans") for the persona `induction-cook`, and the draw is truth T1.

<!-- check: project -->
```text
$ shannon project check
The project 'Brindlecast Ironware (made up)' (version 04047a635319) is complete for the type persuasive.
```

`check` exits 0, so the run will not be rejected for an incomplete project. The version is a short
fingerprint of the project's content. The run records it, so you can tell later which project
a run used.

## Start the run

The project's `project.toml` says `type = "persuasive"`, so `shannon run` alone would do. The option
is shown here to make the type visible. The run asks nothing, so it needs no one at the keyboard.

<!-- check: run -->
```text
$ shannon run --type persuasive
Writing type: persuasive (chosen with --type)
Project: /home/you/cast-iron
Writers: anthropic/claude-sonnet-5.5. Scoring model: anthropic/claude-haiku-5.5.
Project: Brindlecast Ironware (made up) (version 04047a635319).
Setup: the reader is persona induction-cook, and the benefit is B1.
Negotiation, attempt 1: starting from truth T1 (drawn at random).
Attempt 1, round 1 on the thesis: the Reader said no.
Attempt 1, round 2 on the thesis: the Reader said yes.
Attempt 1, round 1 on the truths: the Reader said yes.
Agreement on attempt 1: a thesis and 5 truths in proving order.
The title is written.
Question q1 “Isn't cast iron a lot of work?”: ruled planned. 1 asked, 0 accepted so far.
Segment 1 written (part p3).
Question q2 “What if it rusts?”: ruled planned. 2 asked, 0 accepted so far.
Segment 2 written (part p4).
Question q3 “Will it work on my induction hob?”: ruled accept. 3 asked, 1 accepted so far.
Segment 3 written (part p6).
Question q4 “Who founded the company?”: ruled reject. 4 asked, 1 accepted so far.
Segment 4 written (part p1).
Question q5 “Can I cook tomato sauce in it?”: ruled gap. 5 asked, 1 accepted so far.
A gap was recorded: a question no truth in the project answers.
Segment 5 written (part p2).
Question q6 “Isn't it a lot of work to keep up?”: ruled strengthen. 6 asked, 1 accepted so far.
Segment of part p3 rewritten (strengthen).
Segment 6 written (part p5).
The Reader had no question.
The conclusion is written.
The Reader's verdict on the draft: yes.
Handing the draft over to the edit loop.
Pass 1: mean disjointedness 0.39, signal smoothness 0.39, 0 noise sentence(s); moved 0, removed 0, split 0, merged 0
The Reader's verdict on the final text: yes.
Saved the article to /home/you/cast-iron/final.md (200 words), a copy to /home/you/cast-iron/articles/2026-12-20_08-29-24.md, and the report to /home/you/cast-iron/report.md.
Converged: the edit loop reached stability, so another pass would not have changed the work.
  Gaps were found (1): questions or reasons that matter to this reader and that no truth in the project answers. The article does not answer them; adding truths to the project may close them.
The record of every turn is /home/you/cast-iron/.shannon/runs/2026-12-20_08-29-24/record.jsonl.
```

The same lines would appear for a real run, with different wording and numbers. Here is what they
say, in order.

### Setup and negotiation

<!-- check: run -->
```text
Setup: the reader is persona induction-cook, and the benefit is B1.
Negotiation, attempt 1: starting from truth T1 (drawn at random).
Attempt 1, round 1 on the thesis: the Reader said no.
Attempt 1, round 2 on the thesis: the Reader said yes.
Attempt 1, round 1 on the truths: the Reader said yes.
Agreement on attempt 1: a thesis and 5 truths in proving order.
```

The Writer chose the benefit and the persona and worded the promise: "Buy one pan and never replace
it." The program drew T1 as the starting truth. The Writer proposed a thesis resting on four truths:
"a cast-iron pan is the last frying pan you need to buy, because nothing on it can wear out that you
cannot restore yourself."

The Reader, shown only who she is, the promise and the thesis, said no: she has heard that cast iron
rusts. The Writer looked for a truth that answers rust, found T3 (surface rust can be scrubbed off and
the pan seasoned again), added it and rewrote the thesis. That is case (a) of the specification's
NG-4. In round 2 the Reader said yes. The Writer then put the five truths in the order of a proof, T7,
T1, T2, T3, T5, and the Reader said these steps would convince her. Three requests went to the
Reader, and the starting outline has five parts, `p1` to `p5`, one per truth in that order.

### The writing loop

The Writer wrote a title. Then each pass of the loop is one question, one ruling and one segment.
This is Table 13 of the specification, and the run's output matches it row by row:

| After | The Reader's first question | Ruling | Written next |
|---|---|---|---|
| title | Isn't cast iron a lot of work? | `planned` | `p3` (T2), moved up |
| `p3` | What if it rusts? | `planned` | `p4` (T3), moved up |
| `p4` | Will it work on my induction hob? | `accept` | `p6` (T4), a new part for this question |
| `p6` | Who founded the company? | `reject` | `p1` (T7) |
| `p1` | Can I cook tomato sauce in it? | `gap` | `p2` (T1) |
| `p2` | Isn't it a lot of work to keep up? | `strengthen` | `p5` (T5), and the `p3` segment is rewritten |
| `p5` | (none) | `none` | the conclusion |

Read the table against the progress lines:

- **Two questions were answered by parts already planned.** "Isn't cast iron a lot of work?" is
  answered by the seasoning part, `p3`, so the Writer moved it to come next. The same happened to
  rust.
- **One question was accepted.** The induction hob question is fundamental for this reader, and T4
  answers it, so the Writer added a part `p6` for it. This is the only ruling that makes the article
  longer. The progress line says `3 asked, 1 accepted so far`.
- **One was rejected.** The Reader asked who founded the company. The Writer ruled that she would
  believe every step without knowing it, so nothing changed.
- **One became a gap.** The Reader asked about tomato sauce. It is fundamental for this reader, and no
  truth in the project says anything about acidic food. The Writer did not make up an answer. It
  recorded a gap and the run went on.
- **One came back.** The Reader's question about keeping the pan up is the first question again,
  and its answer, `p3`, is already written, so the Writer got one chance to improve the answer and
  rewrote `p3`.
- **The Reader ran out of questions** after the last body segment, and the Writer wrote the
  conclusion.

Six body segments were written, from `n0 = 5` planned parts and one accepted question. The
specification's feasibility figures count 12 requests to the Reader and 19 to the Writer for this
run, 31 in all (see [what a run costs](persuasive-writing.md#what-a-run-costs)). The report counted 12 and
21: the 19, plus two requests of the edit loop (stitching and humanizing).

### The ending, editing and the final verdict

<!-- check: run -->
```text
The conclusion is written.
The Reader's verdict on the draft: yes.
Handing the draft over to the edit loop.
Pass 1: mean disjointedness 0.39, signal smoothness 0.39, 0 noise sentence(s); moved 0, removed 0, split 0, merged 0
The Reader's verdict on the final text: yes.
```

The Writer wrote a conclusion that rests only on truths the body used. The Reader read the whole draft
and said yes, so no revision pass was needed. After a no the Writer would rewrite the segments the
Reader's reasons point at, up to twice. The draft then went to the edit loop, which measured it and
changed nothing, then to the final draft. The Reader read the final text and gave a second verdict.
It is recorded and does not change the outcome.

The run ended Converged and exited 0, and it printed the one fact worth acting on: a gap was found.

## What the run wrote

The article, `final.md`, 200 words:

<!-- check: final -->
```markdown
# The last frying pan you will buy

Is cast iron a lot of work? Less than you fear. Its seasoning is only oil baked onto the iron. When it wears you redo it at home in about an hour in an ordinary oven, and that is the whole job.

If the pan rusts, scrub the rust off with steel wool and season the pan again. Rust is a job for an afternoon, not a reason to throw the pan away.

The pan works on gas, electric and induction hobs, and it goes in the oven. Iron is magnetic, which is what an induction hob needs.

A nonstick pan has a coating, and a coating wears with use. Once it has worn you cannot renew it at home, so you buy another pan, and then another.

A Brindlecast pan is one piece of iron, handle included. It has no nonstick coating, so there is no coating to wear off.

Brindlecast guarantees every pan for life against cracking, and replaces a cracked pan free.

Nothing on a cast-iron pan wears out for good. You can season it again, scrub the rust off, and the maker guarantees it for life against cracking.
```

(This text was written by hand for the scripted Writer. A real article will be different.) The other
files are the report, `report.md`; a copy of the article that the next run will not replace,
`articles/2026-12-20_08-29-24.md`; and, in `.shannon/runs/2026-12-20_08-29-24/`, the record
`record.jsonl`, the report's facts `persuasive-report.json` and the edit loop's own files.

Note that the segments are in a different order from the proof: the answers to the Reader's questions
came first. That is the point of the flow. The article answers the questions in the order this reader
would ask them.

## The report

`report.md` is written for a person. It starts with the outcome and the facts to act on:

<!-- check: report-top -->
```markdown
# Report: The last frying pan you will buy

**Outcome: Converged: the edit loop reached stability, so another pass would not have changed the work.**

> **Gaps were found (1): questions or reasons that matter to this reader and that no truth in the project answers. The article does not answer them; adding truths to the project may close them.**
```

Then it shows the run, the negotiation, and every question with its ruling:

<!-- check: report-questions -->
```markdown
## Questions and rulings

1 question was accepted. The pause comes every 20 accepted questions, and it was not reached.

| Question | Asked after | Ruling | Reason |
|---|---|---|---|
| q1: Isn't cast iron a lot of work? | the title | planned (p3) | A part already planned answers it: seasoning is easy to redo. |
| q2: What if it rusts? | 1 segment(s) | planned (p4) | A part already planned answers it: rust comes off. |
| q3: Will it work on my induction hob? | 2 segment(s) | accept | Her hob is induction, and T4 answers the question. |
| q4: Who founded the company? | 3 segment(s) | reject | She would believe every step without knowing who founded the company. |
| q5: Can I cook tomato sauce in it? | 4 segment(s) | gap | No truth says anything about acidic food. |
| q6: Isn't it a lot of work to keep up? | 5 segment(s) | strengthen (q1) | It is the first question again. |

## Gaps

- Can I cook tomato sauce in it? (ruled a gap on question q5)
```

The table matches Table 13. The sections that follow are the verdicts, the truths behind each paragraph
(each paragraph of the final text with the part it came from and the truths it rests on), the answers
the edit moved away from their question, and the edit loop's own report. Every section is described in
[`persuasive-writing.md`](persuasive-writing.md#reading-the-report).

**The gap is what to act on.** The article does not say whether you can cook tomato sauce in the pan.
For this reader that matters, because her soul document says she makes a tomato sauce often. If
you can vouch for an answer, add a truth to `truths.md`, for example a statement about acidic food and
seasoning, with its source, and run again. The next run can then rule the same question `accept`.
If you cannot, the gap tells you the reader is left with the question.

## The record

Every turn of the run is in `record.jsonl`. `shannon record` prints it one turn to a line, without the
project's text or the article:

<!-- check: record -->
```text
$ shannon record
Record of the run 2026-12-20_08-29-24 (55 entries; times are UTC), in /home/you/cast-iron/.shannon/runs/2026-12-20_08-29-24/record.jsonl

 1  run_start       controller  type persuasive; project Brindlecast Ironware (made up) (version 04047a635319: 25 truths, 3 benefits, 2 personas); unattended; seed 31
 2  selection       writer      persona induction-cook, benefit B1; promise: Buy one pan and never replace it.
 3  draw            controller  start 1 begins from truth T1 (drawn from 25 untried truths)
 4  proposal        writer      4 truths: T1, T7, T2, T5; thesis: A cast-iron pan is the last frying pan you need to buy, because nothi…
 5  reader_request  controller  asks for its thesis
 6  reader_answer   reader      no: I have heard that cast iron rusts, and I do not want a pan that needs…
 7  decision        writer      case a: A truth about removing rust answers the Reader's doubt.
 8  reader_request  controller  asks for its thesis
 9  reader_answer   reader      yes
10  ordering        writer      proving order: T7, T1, T2, T3, T5
11  reader_request  controller  asks for its truths
12  reader_answer   reader      yes
13  agreement       controller  start 1 agrees: a thesis and 5 truths in order T7, T1, T2, T3, T5
14  outline_change  controller  start: the outline has 5 parts, 0 written
15  segment         writer      the title is written (7 words)
16  reader_request  controller  asks for its question
17  reader_answer   reader      asks: Isn't cast iron a lot of work?
18  ruling          writer      question q1 planned: A part already planned answers it: seasoning is easy to redo.
19  outline_change  controller  move p3: the outline has 5 parts, 0 written
20  segment         writer      part p3 is written (33 words, rests on T2)
21  reader_request  controller  asks for its question
22  reader_answer   reader      asks: What if it rusts?
23  ruling          writer      question q2 planned: A part already planned answers it: rust comes off.
24  outline_change  controller  move p4: the outline has 5 parts, 1 written
25  segment         writer      part p4 is written (31 words, rests on T3)
26  reader_request  controller  asks for its question
27  reader_answer   reader      asks: Will it work on my induction hob?
28  ruling          writer      question q3 accept: Her hob is induction, and T4 answers the question.
29  outline_change  controller  add p6: the outline has 6 parts, 2 written
30  segment         writer      part p6 is written (25 words, rests on T4)
31  reader_request  controller  asks for its question
32  reader_answer   reader      asks: Who founded the company?
33  ruling          writer      question q4 reject: She would believe every step without knowing who founded the company.
34  segment         writer      part p1 is written (30 words, rests on T7)
35  reader_request  controller  asks for its question
36  reader_answer   reader      asks: Can I cook tomato sauce in it?
37  ruling          writer      question q5 gap: No truth says anything about acidic food.
38  gap             controller  a gap from a ruling: Can I cook tomato sauce in it?
39  segment         writer      part p2 is written (23 words, rests on T1)
40  reader_request  controller  asks for its question
41  reader_answer   reader      asks: Isn't it a lot of work to keep up?
42  ruling          writer      question q6 strengthen: It is the first question again.
43  rewrite         writer      part p3 is rewritten (strengthen; 42 words, rests on T2)
44  segment         writer      part p5 is written (14 words, rests on T5)
45  reader_request  controller  asks for its question
46  reader_answer   reader      has no question
47  ruling          controller  no question to rule on
48  segment         writer      part conclusion is written (27 words, rests on T7, T2, T5)
49  reader_request  controller  asks for its verdict
50  reader_answer   reader      yes
51  handover        controller  the draft goes to the edit loop with 0 sections and 6 key points
52  edit_pass       controller  pass 1: 0 operations
53  reader_request  controller  asks for its verdict
54  reader_answer   reader      yes
55  run_end         controller  converged; 1 note
```

Read it as a script of the run. Entry 6 is the Reader's first answer, the *no* to the thesis, and
entry 7 is the Writer's decision, case a. Entry 13 is the agreement. Entry 15 is the title. After
that, each question is a `reader_request`, a `reader_answer`, a `ruling` and a `segment`, with an
`outline_change` between them when a ruling moved or added a part (entries 19, 24 and 29). Entry 38
is the gap. Entry 43 is the rewrite that `strengthen` caused. Entry 47 is the program recording the
ruling `none`, since the Reader had no question and the Writer was not asked. Entry 55 ends the run.

To see only some kinds of entry:

<!-- check: rulings -->
```text
$ shannon record --kind ruling --kind gap
Record of the run 2026-12-20_08-29-24 (8 of 55 entries; times are UTC), in /home/you/cast-iron/.shannon/runs/2026-12-20_08-29-24/record.jsonl

18  ruling  writer      question q1 planned: A part already planned answers it: seasoning is easy to redo.
23  ruling  writer      question q2 planned: A part already planned answers it: rust comes off.
28  ruling  writer      question q3 accept: Her hob is induction, and T4 answers the question.
33  ruling  writer      question q4 reject: She would believe every step without knowing who founded the company.
37  ruling  writer      question q5 gap: No truth says anything about acidic food.
38  gap     controller  a gap from a ruling: Can I cook tomato sauce in it?
42  ruling  writer      question q6 strengthen: It is the first question again.
47  ruling  controller  no question to rule on
```

## The checks

`shannon check` makes the specification's checks on the finished run, from the record alone:

<!-- check: check -->
```text
$ shannon check
Checking the run record in /home/you/cast-iron/.shannon/runs/2026-12-20_08-29-24

A persuasive run. The base specification, Table 6 (its edit loop and final text):
...
The persuasive specification, Table 12 (from record.jsonl):
...
PASS  PJ-4                          Only the pause is put to a human, and only in an attended run
...
32 checks: 29 passed, 0 failed, 3 not applicable. The run conforms.
```

It calls no model and costs nothing. Some lines name a part that the record cannot show, for example
whether a segment's claims rest on its truths. Those are printed as "Not checkable from the record" and
are never counted as a pass. `PASS` means the run followed the specification. It does not mean the
article is good. Read it yourself. See [`checking-a-run.md`](checking-a-run.md#checking-a-persuasive-run).

## A run that fails

The specification's second example starts the same run with the benefit fixed as B3, "Cook without any
fat". No truth in the project says cast iron needs no fat, and several say the opposite. The scripted
Reader refuses every thesis, and the scripted Writer finds that no truth can answer her doubt.

<!-- check: fail -->
```text
$ shannon run --type persuasive --benefit B3 --persona induction-cook
Writing type: persuasive (chosen with --type)
Project: /home/you/cast-iron
Writers: anthropic/claude-sonnet-5.5. Scoring model: anthropic/claude-haiku-5.5.
Project: Brindlecast Ironware (made up) (version 04047a635319).
Setup: the reader is persona induction-cook, and the benefit is B3.
Negotiation, attempt 1: starting from truth T1 (drawn at random).
Attempt 1, round 1 on the thesis: the Reader said no.
Negotiation, attempt 2: starting from truth T17 (drawn at random).
Attempt 2, round 1 on the thesis: the Reader said no.
Negotiation, attempt 3: starting from truth T5 (drawn at random).
Attempt 3, round 1 on the thesis: the Reader said no.
No article was written. The report is in /home/you/cast-iron/report.md.
Rejected: no text was produced.
  Start 1 (from T1) was abandoned: the Writer decided no truth can answer the Reader's reasons (case c).
  Start 2 (from T17) was abandoned: the Writer decided no truth can answer the Reader's reasons (case c).
  Start 3 (from T5) was abandoned: the Writer decided no truth can answer the Reader's reasons (case c).
  No agreement after 3 starts, the most allowed.
The record of every turn is /home/you/cast-iron/.shannon/runs/2026-12-20_08-32-43/record.jsonl.
```

Three attempts, each from a different starting truth, ended in case (c), and the run was Rejected with
the reason `no agreement`. It exits 2. No article was written, and `report.md` holds the three
theses and the Reader's reasons against each. That is what you need to see: the truths do not reach
that benefit. You can add truths, choose another benefit, or choose another persona. See
[When negotiation fails](persuasive-writing.md#when-negotiation-fails).

## Where to go next

- To write your own project and make a real run: [the README](../README.md#persuasive-writing) and
  [making your first real run](first-persuasive-run.md).
- What each ruling, setting and option means, and what a run costs: [`persuasive-writing.md`](persuasive-writing.md).
- How the code does each step: [`components.md`](components.md#the-persuasive-flows-reader-and-writer),
  [`persuasive-state.md`](persuasive-state.md) and [`run-record.md`](run-record.md).
