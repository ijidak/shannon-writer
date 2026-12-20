# Using the harness

Type `shannon` in the folder that holds (or will hold) your piece. That folder is the writing project. You get a banner, a prompt and a status line at the bottom showing the project, the writing models, the scoring model and the state of the run (`Ready` before anything starts, then the specification's Planning, Drafting, Measuring, Reshuffling, Finalizing, Delivered or Rejected). The model names come from the settings.

Type what you want written in plain words, or a slash command. Plain text starts the planner's interview for a new piece (the [Quick start](../README.md#quick-start) walks through it); if the folder already has a `brief.toml`, use `/run` instead. Tab completes commands, the up arrow recalls earlier input, and pasting several lines sends them as one input. When the harness has asked you something, the prompt changes from `>` to `?` and your next line is the answer (an empty line too); a slash command still works and the question waits.

| Command | What it does |
|---|---|
| `/help` | List the commands |
| `/new` | Start a new piece in this project. The brief of the piece before moves to `.shannon/briefs/` |
| `/brief` | Show the brief (brief.toml) and where each answer came from. `/brief edit` opens it in your editor |
| `/plan` | Build the outline from the brief, show it, and ask "Approve this outline? (yes / edit / re-plan)" |
| `/draft` | Write the initial draft from the approved outline, shown as it is written |
| `/edit` | Measure and reshuffle the draft until it is stable: one line per pass, then the chart |
| `/final` | Stitch and humanize the edited work into final.md, and write report.md |
| `/run` | Do everything that is left: plan, draft, edit and finalize, stopping only for the outline's approval. Under a writing type other than `outlined`, it runs that type instead (see [A persuasive run in the harness](#a-persuasive-run-in-the-harness)) |
| `/type` | Show the writing type of the next run and where it comes from. `/type NAME` chooses one for this session |
| `/status` | Show the project, the models, the writing type, the state of the run and where the piece is |
| `/report` | Show the report of the last run (report.md) |
| `/project` | Show the project's truths, benefits and personas (the same as `shannon project show`; see [projects.md](projects.md)) |
| `/config` | Show the settings and where each one came from |
| `/model` | Show or change the writing and scoring models |
| `/clear` | Clear the screen |
| `/quit` | Leave the harness |

`/plan`, `/draft`, `/edit` and `/final` run one mode each, in that order, so you can stop and look after each; `/run` does whatever is left. Each needs the step before it and says so if it is missing ("There is no outline yet. Type /plan first, or /run to do everything."). If you change `brief.toml` (with `/brief edit`, by answering `edit` at the approval, or in another window), the outline and the draft made from the old brief are dropped and planning starts again.

Every run has a writing type, fixed when `/run` is typed and before any model is asked. `/type NAME` sets it for the session; otherwise it is the `type` key of `project.toml` in the project folder, if there is one, and otherwise `outlined`, which is the run this page describes. `/status` shows it. `/type` while a run waits for the outline's approval does not change that run; it applies from the next `/run`. See [Writing types](#writing-types) below.

Planning, drafting, the edit loop and the final draft run in the background. While one runs, the screen shows its progress and does not take input. Errors are plain sentences that say what to do next, such as "The scoring model rejected the key. Run `shannon doctor`."

`/config` shows every setting, its value and where the value came from, then whether each API key
was found (never the key). `/model` shows the three model slots (primary writer, secondary writer,
scoring model). `/model <slot> <model>` changes one model and `/model <slot> <provider> <model>`
changes its provider too, in your user `config.toml`:

```
/model scorer google/gemini-3.5-flash-lite
/model secondary anthropic claude-sonnet-5-5
```

Ctrl-C clears a half-typed line. While a run is working, Ctrl-C stops it between steps: the run's record is completed and kept, the text as it stood is delivered if anything had been measured (the outcome is then Partial), and the outline stays approved so `/run` can write the piece again. Ctrl-C twice on an empty prompt, Ctrl-D or `/quit` exits. If `shannon` is not running in a terminal (its input or output is piped), it prints `--help` and exits.

Files in the project folder: `brief.toml`, `final.md` and `report.md` are yours to read and edit. Everything else the program writes goes under `.shannon/`: the input history (`.shannon/history`), briefs that `/new` set aside (`.shannon/briefs/`) and one folder per run, `.shannon/runs/<date>_<time>/`. A run's folder holds the Controller's record (`run.json`, `brief.json`, `outline.json`, `passes/`, `final.json`, `report.json`), the scoring model's answer cache (`scoring-cache.jsonl`), the draft when `/draft` wrote one (`draft.md`) and the record of an edit loop that `/edit` ran on its own (`edit-loop/`). Nothing is written until you type something.

## Writing without the screen: `shannon run`

`shannon run` writes a piece from a brief and prints its progress as plain lines, so it works in a script or with its output sent to a file. It does what `/run` does:

```bash
shannon run                                  # brief.toml in the current folder
shannon run --brief notes/brief.toml --yes   # another brief; approve the outline without asking
shannon run --project ~/pieces/basil --yes   # another project folder
shannon run --review --yes                   # have the second writer review this run
shannon run --help
```

| Flag | What it does |
|---|---|
| `--brief FILE` | The brief to write from (default: `brief.toml` in the project folder). [The brief](brief.md) shows the format. Answers the planner works out are written back to it, marked derived |
| `--project DIR` | The project folder, where `final.md`, `report.md` and `.shannon/` go (default: the current folder) |
| `-y`, `--yes` | Approve the outline, and the answers the planner worked out, without asking |
| `--review`, `--no-review` | Turn [review by the second writer](review.md) on or off for this run, whatever `review.enabled` says |
| `--type NAME` | The writing type (default: the `type` key of `project.toml` in the project folder, else `outlined`). See [Writing types](#writing-types) |
| `--persona ID`, `--benefit ID`, `--truth ID`, `--length N`, `--attended` | Options of `--type persuasive` only. See [A persuasive run](#a-persuasive-run) |

Without `--yes` it shows the outline and reads the answer to "Approve this outline? (yes / edit / re-plan)" from standard input. If there is no answer (the input is empty), nothing is drafted.

| Exit code | Meaning |
|---|---|
| 0 | The run ended as Converged or Bounded |
| 1 | The run ended as Partial |
| 2 | The run ended as Rejected, or no run was made: an unknown writing type, no brief, settings that do not load, a missing key, or an outline that was not approved |

Ctrl-C stops the run after its current step and keeps the record; Ctrl-C a second time quits at once.

## Writing types

A writing type decides how a run's draft comes to exist. A run has exactly one, chosen before anything else happens, and its record names it. `shannon types` lists the types, each with what it does and what it needs:

```
$ shannon types
Writing types:
  outlined    Plan an outline from a brief, draft it in one request, then edit and finalize it (the default).
              Needs no project corpus: a brief (brief.toml, or the interview in the harness).
  persuasive  A Writer and a simulated Reader agree on a thesis, then the Writer answers the Reader's questions one segment at a time.
              Needs a project: truths.md (at least 3 truths), benefits.md (at least 1 benefit) and personas/<id>.md (at least 1 persona with a soul document).

Choose one with `shannon run --type NAME`, `/type NAME` in the harness, or type = "NAME" in project.toml. Without one, a run is outlined.
```

The type is chosen in this order:

1. `shannon run --type NAME`, or `/type NAME` in the harness (for the rest of the session);
2. otherwise the `type` key of `project.toml` at the top of the project folder, if the file exists and has the key (only that key is read here);
3. otherwise `outlined`.

A name that is not a type, a `project.toml` that is not valid TOML, or a `type` that is not a non-empty string is an error, and nothing is run; the message lists the types, and is worded as `shannon project check` words the same problem. A type may have options of its own for `shannon run`; `shannon run --help` lists them under "options for --type NAME", and giving one to a run of another type is an error.

`outlined` is the run the rest of this page describes. When a type is given or comes from `project.toml`, `shannon run` first prints a line such as `Writing type: outlined (chosen with --type)`; with neither, its output is as it always was. An outlined run's `run.json` records `"type": "outlined"`; a record written before types existed has no `type` and reads as outlined. ADR 0021 records these choices.

## A persuasive run

`shannon run --type persuasive` (or a `project.toml` that says `type = "persuasive"`) writes an
article from the project in the folder, with nobody present. The code is
`shannon_writer/persuasive/run.py`; ADR 0030 records the choices this page describes.

This section is the reference for the command. What a run does in plain words, what the rulings
and gaps mean, and what a run costs are in [`persuasive-writing.md`](persuasive-writing.md); one
run is followed from start to report in [`persuasive-walkthrough.md`](persuasive-walkthrough.md).

```bash
shannon run --type persuasive --project ~/cast-iron [--persona ID] [--benefit ID] [--truth ID] [--length N] [--attended]
```

| Option | Meaning |
|---|---|
| `--persona ID` | The persona the article is written for (default: the project's `[defaults]`, else the Writer chooses and says why) |
| `--benefit ID` | The benefit it promises (default: the project's, else the Writer chooses) |
| `--truth ID` | The starting truth of the first attempt at an agreement (default: the project's, else drawn at random) |
| `--length N` | The requested length in body segments (default: the project's, else `persuasive.length`) |
| `--attended` | Ask on standard input at each pause: `continue`, `wrap up` or `stop`. Without it nothing is asked and the run wraps up at the pause |
| `--estimate` | Print how many requests a run of this project with these options can make, and which models would play the Writer, the Reader and the scoring model; make no request and exit (0, or 2 for an incomplete project). The same estimate is printed when a real run starts. See [`first-persuasive-run.md`](first-persuasive-run.md) |

A value given here wins over the project's, which wins over the settings (PJ-5). An identifier
that is not in the project is an error before the run starts: nothing is run and the exit code
is 2. `--brief` and `--yes` do not apply to this type; if they are given the run says so and goes
on. In the harness, `/type persuasive` then `/run` runs it attended: you answer the pause on
the screen ([below](#a-persuasive-run-in-the-harness)).

What it does, in order (Algorithm 1 of the specification):

1. Loads the project once. That snapshot is what the run uses, whatever happens to the files
   afterwards (PJ-6).
2. Works out the limits, creates the run folder, builds the two models, and writes the
   `run_start` entry of `record.jsonl`: the type, the whole snapshot with its version, the limits,
   which model plays the Writer and the Reader, whether the run is attended, the choices fixed for
   it and the seed of its random draws ([`run-record.md`](run-record.md)).
3. Checks the project is complete for the type. If not, the run ends Rejected with one line per
   problem, before any request to a model (PJ-3).
4. Setup and negotiation, the writing loop, the ending, the hand-over to the edit loop and the
   final draft, and the Reader's verdict on the final text ([`components.md`](components.md)).
5. Writes the `run_end` entry, then the files.

It prints one line per step: each attempt and round of the negotiation, each question with its
ruling and the number asked and accepted so far, each segment written, the pause, the verdicts
and each pass of the edit loop. It does not print the project's text or the article.

What it writes, all inside the project folder and none of it to the corpus files (PJ-7):

| File | What it is |
|---|---|
| `final.md` | The article, when one was delivered |
| `articles/<run folder name>.md` | A copy of the same article, so that the next run does not replace it |
| `report.md` | The report (below) |
| `.shannon/runs/<run>/record.jsonl` | Every turn of the run ([`run-record.md`](run-record.md)); `shannon check` checks it against the persuasive specification's Table 12 ([`checking-a-run.md`](checking-a-run.md#checking-a-persuasive-run)) |
| `.shannon/runs/<run>/persuasive-report.json` | The report's facts, for programs |
| `.shannon/runs/<run>/run.json`, `passes/`, `final.json`, `report.json` | The edit loop's own record, when the draft went through it; `shannon check` reads it |

**The report** adds to the edit loop's report (RC-6): the project and its version; the type; the
persona, benefit, promise, thesis and starting truth; the negotiation exchange; every question
with its ruling; the gaps; the number of accepted questions and whether the pause was reached;
both verdicts with their reasons; the truths behind each paragraph; and every answer the edit
moved away from its question. Three facts go at the top when they are true: the pause was
reached, gaps were found, a verdict was *no*. A draft whose last verdict was *no* is delivered
and never called convincing (EN-6). The same lines are the `run_end` entry's `notes`, with
anything else to know, such as that one model played both roles.

### The outcome of a persuasive run

The outcome is one of the four every run has, and the exit code follows from it as for any run.
The three facts above are reported beside the outcome and never change it.

| How the run ended | Outcome | Reason in `run_end` | Exit | Article |
|---|---|---|---|---|
| The project is not complete for the type | Rejected | `incomplete project` | 2 | none |
| Negotiation found no agreement after its attempts | Rejected | `no agreement` | 2 | none |
| A request failed in setup or negotiation | Rejected | `fault` | 2 | none |
| The Writer failed before any body segment was written | Rejected | `fault` | 2 | none |
| Stopped (Ctrl-C, or *stop* at the pause) before any body segment | Rejected | `stopped` | 2 | none |
| *Stop* at the pause, or Ctrl-C during the writing loop or the ending, after a body segment | Partial | `stopped` | 1 | the draft as it stood; no further stage |
| A fault cut the drafting short (the Reader failed at a consultation, the Writer failed to rule, to write a segment or the conclusion, or at a revision), and the edit loop ran | Partial, or Rejected if the edit loop delivered nothing | `fault` | 1 or 2 | the edited text |
| Ctrl-C during the edit loop | The edit loop's (Partial or Rejected) | `stopped` | 1 or 2 | what the edit loop had |
| Otherwise (the Reader's verdict missing, or *no*, included) | The edit loop's: Converged, Bounded, Partial or Rejected | none, or `fault` for Partial and Rejected | 0, 0, 1 or 2 | the final text |

`combine_outcome` in `persuasive/run.py` is this table; `tests/test_persuasive_run.py` checks it.

## A persuasive run in the harness

With the type set to `persuasive` (`/type persuasive`, or `type = "persuasive"` in `project.toml`),
`/run` starts a persuasive run on the project folder. ADR 0032 records the choices on this page.

```
> /type persuasive
The writing type is now persuasive for this session. The next /run uses it.
> /run
The project Brindlecast Ironware has 25 truths, 3 benefits and 2 personas.
Fixed for this run: length 8 segments.
Left open: the persona: the Writer will choose it and say why; the benefit: the Writer will choose it and say why; the starting truth: it will be drawn at random.
You will be asked at every 20 accepted questions whether to continue, wrap up or stop. Ctrl-C stops the run and keeps its record.
Setup: the reader is persona induction-cook, and the benefit is B1.
...
```

Before the run starts the harness says what is fixed for it (the persona, benefit and starting
truth that the project's defaults fix, and the length) and what is left to the Writer or to a
random draw. Then it shows progress as it happens: each round of the negotiation with the Reader's
answer, each question of the Reader with the Writer's ruling and its reason, each segment as it is
written, and each verdict. It does not show the project's text or the article. `/report` shows the
report afterwards, and `shannon record` shows every turn.

**The pause.** A run started from the screen is attended. Every `persuasive.pause_every` accepted
questions (20 by default) the run stops and asks, on the screen, with the prompt changed to `?`:

```
20 reader questions have been accepted so far. Continue, wrap up or stop?
```

| Answer | What happens |
|---|---|
| `continue` (or `c`) | The Reader is asked again after each segment |
| `wrap up` (or `w`) | The Reader is not asked again; the parts that remain are written, then the ending and the edit loop |
| `stop` (or `s`) | The run ends now and keeps the draft as it stands (outcome Partial, or Rejected if no body segment was written yet) |
| anything else | "Please answer continue, wrap up or stop." and the question again, up to three times, then wrap up |
| Ctrl-C at the question | Cancels the question, not the run: the same as no answer, so the run wraps up |

The answer is the `pause` entry of the record (`human` and the choice; `controller` and no choice
for a question left unanswered). A slash command typed while the question waits shows the question
again. `shannon run` is different: without `--attended` it asks nothing, and with it it reads the
answer from standard input.

**The status line** shows where the run is, by the names of the states of Figure 2 of the
specification: Setup, Thesis negotiation, Truth negotiation, Writing, Paused, Ending, Revising,
Editing and Final verdict. When the run ends it shows Delivered or Rejected (Ready after a
Ctrl-C), as an outlined run does. The names come from the run's own state, read as each entry is
written to the record, which is where the progress lines come from too. `/status` shows the same
as its State.

**Ctrl-C** with no question waiting stops the run after its current step, as for any run; the
record is kept and the outcome is as the table above says.

**The commands of the outlined type.** `/brief`, `/plan`, `/draft`, `/edit` and `/final`, and plain
text (which would start the outlined interview), belong to the outlined type. When the type is
persuasive each says so in one line and points to `/run` and `/type outlined`. `/report` shows the
report of the last run of either type.

## Reading a run: `shannon record`

```bash
shannon record [RUN] [--project DIR] [--json] [--kind KIND ...]
```

Prints the record of a persuasive run, one entry to a line: its sequence number, its time (UTC),
its kind, who acted (`writer`, `reader`, `controller` or `human`) and a short summary of what was
said or decided. It reads `.shannon/runs/<run>/record.jsonl` and calls no model.

```
$ shannon record
Record of the run 2026-12-20_16-19-30 (33 entries; times are UTC), in .../record.jsonl

 1  2026-12-20 16:19:30  run_start       controller  type persuasive; project Brindlecast Ironware (version be81764e089a: 25 truths, ...); unattended; seed 7
 ...
14  2026-12-20 16:19:30  reader_answer   reader      asks: Who founded the company?
15  2026-12-20 16:19:30  ruling          writer      question q1 reject: Beside the point for this reader.
16  2026-12-20 16:19:30  segment         writer      part p1 is written (9 words, rests on T11)
...
```

| Argument | Meaning |
|---|---|
| `RUN` | The run: its folder name under `.shannon/runs/`, or the path of its folder or of its `record.jsonl`. Default: the latest run of the project |
| `--project DIR` | The project folder (default: the current folder) |
| `--kind KIND` | Show only entries of this kind. Repeat it for several. The kinds are those of [`run-record.md`](run-record.md) |
| `--json` | Print the raw lines instead, one JSON object per entry, as in the file |

**It does not print the project's text or the article** unless `--json` is given. A segment shows
its part, its word count and the truths it rests on, and a question, a reason or a thesis is cut
off after 70 characters. `--json` prints everything, including the snapshot of the project in
`run_start` and every paragraph, so take care where it goes (the record file is readable by its
owner only for the same reason).

| Exit code | Meaning |
|---|---|
| 0 | The record was printed (a `--kind` that matches nothing too) |
| 2 | There was no record to print: no such run, no runs, a run folder with no `record.jsonl` (an outlined run keeps its record in `run.json`; `shannon check` reads that one), a record that cannot be read, or a `--kind` that is not a kind |

A record whose last line was cut short (a run that was killed) is printed, followed by a line
saying so.
