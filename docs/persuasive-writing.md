# Persuasive writing

The `persuasive` writing type writes an article from a **project** you prepared in advance, with
nobody present. Two models take part. The **Writer** writes. A simulated **Reader**, who plays one
kind of person you described, tests what the Writer writes by saying what they would ask next.
The Writer may only claim what your **truths** say.

This page is the detail behind the [README](../README.md#persuasive-writing). It says what happens
in a run, how to prepare a project that works, how to read the report, and what a run costs. To see
a whole run first, read [the walk-through](persuasive-walkthrough.md). To make your first real run,
see [making your first real run](first-persuasive-run.md).

The design is in [the specification](../system-design/persuasive-writing/persuasive-writing-flow-design-spec.pdf).
You do not need it to use the program. Codes such as NG-4 or RU-6 below point into it.

## The path in five commands

```bash
shannon project init                                  # 1. write starter files; fill them in
shannon project check                                 # 2. is the project complete? (exit 0 yes, 2 no)
shannon run --type persuasive                         # 3. write the article; it asks nothing
shannon record                                        # 4. read what happened, one turn to a line
shannon check                                         # 5. check the run against the specification
```

Steps 1, 2, 4 and 5 call no model. Step 3 does, and costs money (see [What a run costs](#what-a-run-costs)).
To try it without writing a project, copy [`examples/persuasive-cast-iron`](../examples/persuasive-cast-iron/README.md)
and run the same commands in the copy: a run writes into its project folder.

## What happens in a run

The order is fixed. Each step is written to the [record](run-record.md) as it happens.

1. **Load and check the project.** The run reads the project once and keeps that snapshot. If the
   project is not complete, the run ends Rejected before any model is asked.
2. **Setup.** The Writer chooses whichever of the persona and the benefit you did not fix, and
   says why. It then words the benefit for that persona in one sentence, the **promise**. The
   promise does not change for the rest of the run.
3. **Negotiation.** The program draws a starting truth at random (or uses the one you gave). The
   Writer picks the truths that will carry the argument and writes a **thesis**: the one claim the
   article sets out to prove. Then the Reader is asked two questions, one after the other:
   - *Thesis.* Shown only who they are, the promise and the thesis: "are you convinced you would
     get the benefit if this were true?" A *no* comes with reasons. The Writer decides whether a
     truth can answer them (change the truths and the thesis), whether the thesis only needs better
     wording, or whether no truth can answer them (give up this start). Then the Reader is asked again.
   - *Truths.* Once the thesis is agreed, the Writer puts the truths in the order of a proof and
     the Reader is shown them in that order: "do these truths prove the thesis?"

   Each question has at most `persuasive.max_rounds` rounds, and a failed start is followed by a
   new one from a different truth, up to `persuasive.max_starts`. Nothing is written until both
   answers are *yes*.
4. **The writing loop.** The Writer writes a title that states the promise. Then, for each
   **segment** (one paragraph, with its heading if it has one):
   1. The Reader is shown the article so far and says the first question that comes to mind, or
      says it has none.
   2. The Writer **rules** on the question (see [The seven rulings](#the-seven-rulings)). A ruling
      can move a planned segment up, add one, or change nothing.
   3. The Writer writes one segment from the next planned part of the outline.

   The loop ends at the first question after which no planned part is left.
5. **The ending.** The Writer writes a conclusion that rests only on truths the body used. The Reader
   reads the whole draft and gives a verdict, *yes* or *no*. After a *no* the Writer rewrites the
   segments the reasons point at, up to `persuasive.max_revisions` times, and the Reader is asked again.
6. **Editing and the final draft.** The draft goes to the same edit loop and final draft as every
   run, with the conclusion kept last. Those stages score sentences and paragraphs, cut what does not
   help and reorder the rest, as [the README](../README.md#the-scoring-model) describes.
7. **The final verdict.** The Reader reads the final text and gives a second verdict. It is
   recorded and reported, and it does not change the outcome. It exists because editing reorders
   paragraphs and can separate an answer from the paragraph that raised its question.

The Reader keeps nothing between requests. Each request is a new conversation, and the Reader sees only
what a real reader would: its soul document, the promise, the thesis, and (when asked) the truths
or the text. It never sees the outline, the benefits, your other personas, its own earlier questions
or the Writer's rulings. A Reader that could see them would stop asking the questions the article
most needs to answer. The Writer sees everything the run holds.

## Preparing a project that works

The format of the files is in [`projects.md`](projects.md). This section is about what to put in them.
To have an agent build the project from your notes, give it
[`preparing-a-project.md`](preparing-a-project.md): the questions a project answers and the rules
for working from notes.
The examples are from [`examples/persuasive-cast-iron`](../examples/persuasive-cast-iron/README.md),
a made-up seller of cast-iron pans.

### A soul document

A persona's soul document is the whole file in `personas/<id>.md`. The Reader is told to be this
person and to answer as they would. The program asks for no structure, but the good ones say:

- **who the reader is**, as a person in a situation, in prose;
- **what they already believe**, including what is wrong, since their doubts are what the Reader
  will ask about;
- **what they want and will not accept**;
- **when they doubt a claim**, in words they would notice ("lifetime", "effortless");
- **what settles a doubt** for them.

From the induction-cook persona:

> She has heard about cast iron, mostly from people who enjoy talking about it. What she believes
> is that it is heavy, that it rusts if you look at it wrong, that you must never let soap near it
> ... She is open to being wrong about all of this, but she starts from suspicion.
>
> What settles a doubt for her is a plain account of what goes wrong and how she would put it right
> herself, with a time attached that she can picture fitting into a Sunday afternoon.

Specific beats general. "She often makes a tomato sauce" gives the Reader a question to ask
("Can I cook tomato sauce in it?") that "she cooks a lot" would not. A soul document of about 400
words is enough; the two in the example are 476 and 413. A persona that only lists traits
("busy, skeptical, price-conscious") gives the Reader little to be skeptical about. A soul document
that argues for your product makes the Reader too easy to convince, and the run then tests nothing.

### A truth

A truth is a statement you vouch for. The run may claim anything a truth says and nothing else.

- **One claim to an item.** "Seasoning is oil baked onto the iron, and it can be redone at home
  in about an hour in an ordinary oven" is one claim about one thing. Several claims in one item
  make a rule such as "the segment rests on truth T9" less useful, and make a gap harder to close.
- **Say it plainly, with its number.** "Redone at home in about an hour" settles a doubt that
  "easy to maintain" does not.
- **Add a `Source:` line** when you have one. The Reader sees the source with the statement, and a
  truth the seller alone vouches for reads differently from a general fact.
- **Include the unwelcome truths.** The example lists that a cast-iron pan is heavy (T20, T21) and
  that its handle gets hot (T19). A Reader who doubts weight needs a truth to be answered with, or the
  question becomes a gap.
- **Only what you can stand behind.** Nothing checks a truth against the world. If a truth is wrong,
  the article will be wrong, and the run will have followed its rules.

Three truths is the least a run accepts (`persuasive.min_truths`). The example has 25.

### A benefit

A benefit is something a reader might want, written as a short statement:

```markdown
- B1: Stop replacing frying pans.
- B2: A proper brown crust on a steak, cooked at home.
```

The Writer words it for the chosen persona to make the promise, so keep it general and leave the
persona's own words out. A benefit is only worth listing if your truths can carry it. The example's
B3, "Cook without any fat", is there on purpose: no truth says cast iron needs no fat, and several say
the opposite, so a run given B3 should end with no agreement (see
[When negotiation fails](#when-negotiation-fails)).

## The seven rulings

After each question the Writer gives one **ruling** with a reason. It tests them in a fixed order
and gives the first that holds (RU-1): a question is tested for being a repeat before anything else,
and for being fundamental before the Writer looks for truths to answer it.

| Ruling | When | What it does |
|---|---|---|
| `none` | The Reader has no question | Nothing. The program records it without asking the Writer |
| `strengthen` | The question repeats one that was ruled `accept` or `planned`, whose answer is written, and it has not been strengthened before | The Writer rewrites that answer in its place. Nothing is added |
| `repeat` | The question repeats an earlier one in any other case | The earlier ruling stands. Nothing changes |
| `reject` | The question is not fundamental | Nothing changes |
| `planned` | A segment still to be written already answers it | That segment moves up to be written next |
| `accept` | Truths in the project can answer it | Up to `persuasive.answers_per_question` new segments are added, to be written next. This is the only ruling that makes the article longer |
| `gap` | It is fundamental and no truth can answer it | The question is recorded as a gap. Nothing is added |

A question is **fundamental** when, left unanswered, this reader would withhold belief in a truth
the article uses, in the step from the truths to the thesis, or in the step from the thesis to
the benefit (RU-4). A question can be natural and easy to answer and still not be fundamental: "Who
founded the company?" is `reject` for the induction cook, because she would believe every step
without knowing it.

`strengthen` exists because the Reader has no memory. If a question comes back after its answer is
in the text, the text did not answer it for this reader, and the Writer gets one chance to improve
the answer. After that the same question is a `repeat`.

**Reading the rulings in the report.** The report's table "Questions and rulings" has one row per
question: its number (`q1`), what the Reader asked, when it was asked (after the title or after N
segments), the ruling and the Writer's reason. A `planned` row names the segment moved up, such as
`planned (p3)`. A `strengthen` or `repeat` row names the earlier question, such as `strengthen (q1)`.
A question the Writer failed to rule on is shown as `unruled`. The ruling `none` is not a row, since
there was no question; it is in the record. The line above the table says how many questions were
accepted and whether the pause was reached.

A long table of `reject` rows means the Reader's questions are beside the point for this persona.
A long run of `accept` rows means the article is growing: see [What a run costs](#what-a-run-costs).

## Gaps

A **gap** is a question that matters to this reader and that no truth in the project answers. The
run does not make up an answer. It records the gap, goes on, and lists it in the report under
"Gaps", and at the top of the report as one of three facts when there is any. In the worked example the Reader asks
"Can I cook tomato sauce in it?" and the project has no truth about acidic food.

A gap is not a failure, and it does not change the outcome. It tells you what the article cannot
yet answer for this reader. You have two choices:

- **Add a truth.** If the answer is true and you can vouch for it, add it to `truths.md` and run
  again. The next run can then rule the same question `accept`. Add it only if it is true: a gap is a
  prompt to find the fact, not to write one.
- **Accept it.** Some questions have no good answer, or are not worth answering in this
  article. The reader is left with the question. The report still shows it, so that you know.

A gap can also come from a verdict. When the Reader says *no* to the draft with reasons that no
truth can address, the Writer lists those reasons as gaps. The report says whether a gap came from a
ruling or from a verdict reason.

## When negotiation fails

If no thesis and set of truths satisfy the Reader within the limits, the run ends **Rejected** with
the reason `no agreement`, and no article is written (NG-7). This is a result, not a fault. It tells you the
truths may not be enough to carry this benefit to this reader. The exchange is kept and shown in
the report under "Negotiation": each start, each thesis the Writer proposed, and the Reader's
reasons for every *no*.

What to change, in the order worth trying:

1. **Read the Reader's reasons.** They name the doubt the truths do not settle. If it is a missing
   fact, add that truth to the project.
2. **Try another benefit** (`--benefit B1`). The truths may carry one benefit and not another. The
   example's B3 fails for this reason, on purpose.
3. **Try another persona** (`--persona ID`). A persona who doubts something else may agree.
4. **Add truths.** A project near the minimum has little to choose from.
5. **Raise the limits** (`persuasive.max_starts`, `persuasive.max_rounds`) only after the above.
   More attempts from the same truths mostly repeat the same refusal, and each costs requests.

A run also ends Rejected with the reason `fault` when a request to a model fails after its retries
during setup or negotiation. That is a problem with the model or the connection, not with the project.
Run `shannon doctor`.

## The pause

The writing loop has no length limit of its own. The only thing that limits how much is written
is how freely the Writer accepts questions. So the run **pauses** every `persuasive.pause_every`
accepted questions (20 by default) and asks what to do. There are three answers:

| Answer | What happens |
|---|---|
| `continue` | The Reader is asked again after each segment, and the loop goes on |
| `wrap up` | The Reader is not asked again. The segments that remain are written, then the ending and the edit loop |
| `stop` | The run ends now and keeps the draft as it stands. The outcome is Partial, or Rejected if no body segment had been written |

**Unattended** is the default for `shannon run`. It asks nothing, and at the pause it wraps up. That
bounds the run: an unattended article has at most `persuasive.pause_every` more body segments than the
starting outline had (25 at the defaults for an outline of 5, as in the worked example), and it never
waits for a person. This is what lets you prepare a project once and leave it.

**Attended** means a person answers the pause. `shannon run --type persuasive --attended` reads the
answer from standard input. In the harness, `/type persuasive` then `/run` is always attended: the
question appears on the screen, and Ctrl-C at it counts as `wrap up`. In both cases an answer that is
not one of the three is asked again, up to three times, and then counts as `wrap up`. The pause and
the harness's other screens are in [`harness.md`](harness.md#a-persuasive-run-in-the-harness).

If an unattended run reaches the pause, the report says so at the top. That usually means the Writer
is accepting a lot of questions, and the article is longer than you asked for.

## Options and settings

A run's choices come from three places, and the nearest wins (PJ-5): an option given when the run
starts, then the project's `[defaults]` in `project.toml`, then the settings.

| Option of `shannon run --type persuasive` | Meaning |
|---|---|
| `--project DIR` | The project folder (default: the current folder) |
| `--persona ID` | The persona the article is written for. Without it: the project's default, else the Writer chooses and says why |
| `--benefit ID` | The benefit the article promises. Without it: the project's default, else the Writer chooses |
| `--truth ID` | The starting truth of the first attempt at an agreement. Without it: the project's default, else drawn at random |
| `--length N` | The requested length in body segments. Without it: the project's default, else `persuasive.length` |
| `--attended` | Ask at the pause, on standard input. Without it nothing is asked and the run wraps up |

An identifier that is not in the project is an error before the run starts: nothing runs, and the
exit code is 2. `--brief` and `--yes` do not apply to this type, and the run says so. The exit codes
and the outcome of every way a run can end are in [`harness.md`](harness.md#the-outcome-of-a-persuasive-run).

| Setting | Default | What it limits |
|---|---|---|
| `persuasive.max_starts` | 3 | Attempts at an agreement, each from a different starting truth |
| `persuasive.max_rounds` | 3 | Rounds in each negotiation of an attempt |
| `persuasive.answers_per_question` | 1 | Segments that may answer one question |
| `persuasive.pause_every` | 20 | Accepted questions between pauses |
| `persuasive.max_revisions` | 2 | Revision passes after a *no* to the draft |
| `persuasive.length` | 8 | Requested length in body segments. It sizes the starting outline; it does not cap the article |
| `persuasive.accept_rate` | 0.4 | The share of questions you expect to be accepted. It also sizes the starting outline |
| `persuasive.min_truths` | 3 | The fewest truths a project may have, and the smallest starting outline |
| `roles.persuasive_writer` | primary | Which writing model plays the Writer |
| `roles.reader` | secondary | Which writing model plays the Reader |

The starting outline holds the number of truths worked out from `length` and `accept_rate`: with the
defaults, 4. Every setting, with its environment variable and how to change it, is in
[`settings.md`](settings.md#the-persuasive-type). A project can override any `persuasive.*` setting
for itself in a `[persuasive]` table of `project.toml`.

**Two models.** The Reader tests the Writer best when it is a different model. Configure a second
writing model with `shannon setup`, and the Reader uses it. With only one, the same model plays both
roles as separate requests that share no context. The report and `shannon doctor` say so.

## What a run costs

A run makes many more requests to the writing models than an outlined run, which makes about two for
drafting. The figures below are **estimates from a model of the flow in the specification (Section 9.3), not
measurements.** No real run has been made yet, so there is nothing to measure them against. They count
the requests of the drafting flow only, before the edit loop's own requests.

For a run with one start, `r` negotiation requests to the Reader and `n` body segments, and a first draft
verdict of *yes*:

- The Reader makes about `r + (n + 1) + 2` requests: the negotiation rounds, one question after
  the title and after every segment, and two verdicts.
- The Writer makes about `r + 2n + 3`: one before each negotiation request, one ruling and one
  segment for each body segment, and three more for the selection, the title and the conclusion. Each
  `strengthen` adds one.

The worked example has `r = 3` and `n = 6`: 12 Reader requests and 19 Writer requests, **31 in all**.

The number of segments `n` is not fixed in advance. What drives the cost is how freely the Writer
accepts questions, since each `accept` adds a segment and each segment costs about three requests.
If the Writer accepts 20, 40 or 60 percent of the Reader's questions, the specification's model expects
about 6.5, 9 or 14 segments, and **about 32, 39 or 54 requests**.

What changes the number:

| What | Effect |
|---|---|
| How freely the Writer accepts questions | The main driver. More accepted questions, a longer article |
| `persuasive.length` and `persuasive.accept_rate` | Size the starting outline only. A higher `accept_rate` starts with fewer truths |
| The negotiation | Each round is a Reader and a Writer request. At most 18 Reader requests at the defaults (`2 x max_starts x max_rounds`), and usually 3 to 6 |
| `strengthen` rulings | One more Writer request each |
| Revision passes | Each is a Writer request and another Reader verdict, up to `max_revisions` |
| Retries of a malformed reply | Up to `parameters.t_max` more requests, each |
| `persuasive.pause_every` | Bounds an unattended run. For a starting outline of 5 and the defaults it writes at most 25 body segments and makes at most 48 Reader requests (the specification's bound) |
| The length of the article | Each question and each ruling carries the whole article so far, so the text sent grows with the square of the length. A 9-segment article of 100 words each sends about 4,500 words in questions alone |

Then the edit loop adds its own requests, and its scoring requests usually outnumber the drafting
requests. That cost depends on the size of the article, and is explained in
[The scoring model](../README.md#the-scoring-model). `report.md` lists the requests and tokens of every
model after the run. In a run with scripted models over the example project, which followed the
worked example, the report counted 12 requests for the Reader and 21 for the Writer. That is the 19
of the model plus two for the edit loop's stitching and humanizing, and it agrees with the arithmetic above.

## Where things land

A run writes into the project folder. It never changes `project.toml`, `truths.md`, `benefits.md`
or `personas/`.

| File | What it is |
|---|---|
| `final.md` | The article, when one was delivered |
| `articles/<run>.md` | A copy of the same article that the next run does not replace |
| `report.md` | The report, for a person |
| `.shannon/runs/<run>/record.jsonl` | Every turn of the run, one JSON line each ([`run-record.md`](run-record.md)) |
| `.shannon/runs/<run>/persuasive-report.json` | The report's facts, for programs |
| `.shannon/runs/<run>/run.json`, `passes/`, `final.json`, `report.json` | The edit loop's own record |

The `.shannon/` folder holds your text, so add it to `.gitignore` if the project is in a repository.

### Reading the report

`report.md` starts with the outcome. Three facts follow when they are true: the pause was reached, gaps
were found, or the Reader said *no*. The sections, in order:

| Section | What it shows |
|---|---|
| The run | The project and its version, the models, the limits, the seed of the random draws, the persona, benefit, promise, thesis, starting truth and the truths in proving order |
| Negotiation | Each start and each round: the thesis the Writer proposed, the Reader's answer and reasons, the Writer's decision |
| Questions and rulings | One row per question (see [The seven rulings](#the-seven-rulings)) |
| Gaps | Each gap and where it came from (see [Gaps](#gaps)) |
| Verdicts | The Reader's verdict on the draft and on the final text, with reasons |
| The truths behind each paragraph | For each paragraph of the final text, the part it was written from and the truths it rests on |
| Answers the edit moved away from their question | An answer that no longer follows the segment that raised its question, which the second verdict should be read with |
| Editing and Final draft | The edit loop's report: scores, what each pass did, the signal per paragraph, requests and tokens |

A draft whose last verdict was *no* is delivered. It is never called convincing. Read the reasons
under "Verdicts" before you use the text.

The outcome is one of the four every run has: Converged, Bounded, Partial or Rejected. The exit code
is 0 for the first two, 1 for Partial and 2 for Rejected. The table of how a persuasive run reaches each is in
[`harness.md`](harness.md#the-outcome-of-a-persuasive-run).

### Reading the record

```bash
shannon record                                  # the latest run, one turn to a line
shannon record --kind ruling --kind gap         # only those entries
shannon record RUN --json > record.jsonl        # the raw lines, text included
```

`shannon record` prints the sequence number, the time, the kind, who acted and a short summary, and
leaves out the project's text and the article unless `--json` is given. The kinds are in
[`run-record.md`](run-record.md). `shannon check` makes the persuasive specification's checks from the record
alone, with no model, and prints one line per check ([`checking-a-run.md`](checking-a-run.md#checking-a-persuasive-run)).
`PASS` says the record shows the run followed the specification. It does not say the article is good.

## What leaves your machine

The Writer's provider receives the whole project (every truth, benefit and soul document, since the Writer
chooses among them), the outline, and every version of the article. The Reader's provider receives
the chosen soul document, the promise and the thesis in every request, the truths in the truth
negotiation, and the text so far, the draft or the final text when it asks a question or gives a
verdict. If one model plays both roles, one provider receives all of it. See
[the README](../README.md#what-leaves-your-machine).

## Related pages

- [`projects.md`](projects.md): the files of a project, `shannon project check`, `show` and `init`.
- [`persuasive-walkthrough.md`](persuasive-walkthrough.md): one run, step by step, with its output.
- [`harness.md`](harness.md): the command, the outcome table, the harness, `shannon record`.
- [`run-record.md`](run-record.md) and [`persuasive-state.md`](persuasive-state.md): the record and the state, for people who work on the code.
- [`checking-a-run.md`](checking-a-run.md): what each check of a persuasive run looks at.
- [`../architecture/Architecture.md`](../architecture/Architecture.md#the-persuasive-flow): how the code is laid out.
