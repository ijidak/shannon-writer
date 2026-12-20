# Your first persuasive run

A step-by-step guide to making the first real persuasive run on the example project, and to
reading what it leaves behind. Every step before the run uses no model and costs nothing, except
the one marked in step 2. The run itself makes a lot of requests: the Reader is asked about every
paragraph. Step 3 tells you how many before you start.

The example is [`examples/persuasive-cast-iron`](../examples/persuasive-cast-iron/README.md), a
made-up seller of cast-iron pans. The commands below work on any project folder: replace the
path.

## 0. Work on a copy

A run writes into the project folder (`final.md`, `report.md`, `articles/`, `.shannon/`). It never
touches the corpus files, but keep the repository's example clean anyway:

```bash
cp -R examples/persuasive-cast-iron ~/cast-iron-first-run
```

## 1. Check the project

```bash
shannon project check --project ~/cast-iron-first-run
shannon project show --project ~/cast-iron-first-run
```

`check` prints "is complete for the type persuasive" and exits 0, or one line per problem, each
naming the file, and exits 2. `show` lists the 25 truths, 3 benefits and 2 personas, so you can
see what the Writer may claim. A run refuses an incomplete project before it sends anything, so
this is the cheap place to find out ([`projects.md`](projects.md)).

## 2. Check the settings, and which model plays which role

```bash
shannon config show                # every setting, and where each value came from
shannon doctor --offline           # looks for the keys; sends nothing
shannon doctor                     # one tiny request to each configured model (a few tokens)
```

At the end of `doctor`'s output, under "Persuasive type", is who plays the **Writer** (roles
`persuasive_writer`) and who plays the **Reader** (`reader`). They should be two different models
(two different models test an article better). With one writing model configured,
both roles use it, as separate requests, and `doctor` warns you; to use two, set
`writers.secondary.provider` (or run `shannon setup`). The scoring model is the one the edit loop
uses for its many small requests, so it should be a cheap one ([`settings.md`](settings.md),
[`setup-and-doctor.md`](setup-and-doctor.md)).

## 3. Get the estimate

```bash
shannon run --type persuasive --project ~/cast-iron-first-run --estimate
```

It makes no request to any model and writes nothing. It loads the project, checks that it is
complete (an incomplete one is reported just as a run would report it, and the exit code is 2),
and prints:

- **the models** that would play the Writer, the Reader and the scoring model, from the settings;
- **the starting outline**, how many truths the run begins with, from the length and the accept
  rate ([Equation 1 of the specification](../system-design/persuasive-writing/persuasive-writing-flow-design-spec.pdf)),
  and the **expected number of body segments**, `(outline + accept rate) / (1 - accept rate)`
  (Equation 4);
- **requests to the Reader**, and **requests to the Writer**, each twice:
  - *at most*, for an unattended run, the most it can make. For the Reader this is Proposition 3,
    and the number is the same one the specification works out (47, or 48 with the verdict on the
    final text, when the outline is five truths). The specification gives no such bound for the
    Writer, so that figure is counted the same way and is generous;
  - *expected*, for a run that agrees on the first attempt, from Equation 3. This is an estimate
    from a model, **not a measurement**: it depends mostly on how freely the Writer accepts the
    Reader's questions, and a real run can differ;
- a line that **the edit loop and the final draft add their own requests**. They depend on how
  long the finished article is, so no figure is given. They go mostly to the scoring model, which
  is cheap per request.

On the example with the default settings an unattended run sends at most 46 requests to the Reader
(47 with the verdict on the final text) and expects about 13; the Writer at most 101 and expects
about 21. Retries (a reply that could not be read is asked for again, up to twice) are not counted.

Change the length, persona or benefit on the command line and the estimate follows them. To make
the run smaller, give a smaller `--length`, or lower `persuasive.pause_every`.

## 4. Start the run

For a first run, fix the persona and the benefit the specification's worked example uses, so you
can compare the article with Section 9.2. The starting truth is drawn at random.

```bash
shannon run --type persuasive --project ~/cast-iron-first-run --benefit B1 --persona induction-cook
```

It prints the estimate again, then one line per step: each round of the negotiation, each question
with the Writer's ruling, each segment, the verdicts and each pass of the edit loop. It does not
print the article. With nobody to answer the pause (after 20 accepted questions) it wraps up.

To be asked at the pause instead, add `--attended`: it asks on standard input to *continue*, *wrap
up* or *stop*. An attended run is not bounded, because you may answer *continue* every time. In
the interactive harness (`shannon`, then `/type persuasive` and `/run`) the run is attended and the
question is asked on screen. Ctrl-C stops the run after its current step and keeps the record.

The exit code is 0 for Converged or Bounded, 1 for Partial, 2 for Rejected
([`harness.md`](harness.md#the-outcome-of-a-persuasive-run)).

## 5. Where everything lands

All inside the project folder, and none of it in the corpus files:

| File | What it is |
|---|---|
| `final.md` | The article |
| `articles/<run>.md` | A copy of the article, so the next run does not replace it |
| `report.md` | The report: the outcome first, then the persona, benefit, promise, thesis, the negotiation, every question with its ruling, the gaps, both verdicts, the truths behind each paragraph |
| `.shannon/runs/<run>/record.jsonl` | Every turn of the run |

## 6. Read the record

```bash
cd ~/cast-iron-first-run                         # these two read the latest run of this folder
shannon record                                   # every turn, one to a line
shannon record --kind reader_answer --kind ruling
shannon check
```

`record` prints a short summary of each turn (who acted, and what was said or decided) and never
the article's text. `check` makes every check of the specification's conformance tables on the
record alone, with no model, and prints `PASS`, `FAIL` or `N/A` for each. It exits 0 when none
failed and 1 when one did ([`checking-a-run.md`](checking-a-run.md)). A `FAIL` means the record breaks
a requirement of the specification; it is not a judgement of the article.

## 7. What to look for

`check` cannot tell you whether the article is good. Open `report.md` and the record and ask:

- **Were the Reader's questions the ones a real reader would ask?** Compare them with the soul
  document. A Reader that asks about things the persona would never care about, or that never
  asks, means the soul document, or the Reader model, needs work.
- **Were the Writer's rulings right?** A question ruled *reject* ("beside the point") should
  really be beside the point for this reader; one ruled *accept* should have got an answer.
- **Did the edit loop move answers away from their questions?** The report lists every answer the
  edit moved. The edit loop reorders and removes sentences by its own measure; an answer that now
  sits far from its question is the thing to look at.
- **Did the Writer stay within the truths?** Every paragraph names the truths it rests on. Read
  one that surprised you against `shannon project show`.
- **The three facts at the top of the report**, when true: the pause was reached, gaps were found,
  a verdict was *no*. A draft whose last verdict was *no* is delivered, and never called
  convincing.

## When it goes differently

**Rejected, "no agreement".** The Writer and the Reader could not agree on a thesis and the truths
within the allowed attempts (3 starts of 3 rounds, by default). No article was written, and that
is the run working: the truths do not reach this benefit for this reader. The exchange is all in
the record and the report:

```bash
cd ~/cast-iron-first-run
shannon record --kind reader_answer --kind decision --kind run_end
```

The Reader's reasons for each *no* say what is missing. Either add a truth that answers it to
`truths.md` and run again, choose another benefit or persona, or accept that this benefit cannot
be supported from these truths. (The example's benefit B3, "Cook without any fat", is there to
end this way.) The same reason with `fault` instead is a model that failed to give a usable reply
after its retries: run `shannon doctor`, and look at the `fault` entry in the record.

**Rejected, "incomplete project".** `shannon project check` says what is missing; nothing was sent.

**A gap.** A gap is a question the Reader asked that matters to this reader and that none of your
truths can answer, or a reason in a *no* verdict that no truth can address. The Writer is not
allowed to answer it from its own knowledge, so the article leaves it unanswered, and the gap is
reported (`gap` entries in the record, "gaps" in the report). It is not a fault and does not change
the outcome. It is the most useful thing in the report: it says which truth to add to
`truths.md` before the next run. A run never changes the project for you.

**Partial.** The run was stopped, or a request failed after its retries. The article is delivered
as it stood, and the report and `fault` entries in the record say where it ended.
