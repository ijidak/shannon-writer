# Shannon-Writer

## Background

This is another attempt at creating a better AI ghostwriter. It builds on ideas from my earlier attempt found at [ijidak/ghostwriter](https://github.com/ijidak/ghostwriter).

This particular incarnation attempts to improve AI writing quality by approaching AI writing quality using ideas from information theory. Thus the name, "Shannon Writer".

## The Theory Regarding Why LLM Writing Is Bad

Reader perception of quality in writing occurs because writing induces an 'ideal' sequence of state transitions in the reader's mind as they process a sequence of text from a start to a finish.

However, AI is trained on all human content. And, for various reasons, the majority of human content is not "good" -- it does not induce this ideal sequence of state transitions for the reader.

The reason is that, most humans themselves do not understand how to produce this ideal sequence of state transitions in the reader's mind. And, also that most human writing is paid and low-budget -- e.g. "human slop."

In addition, the goal of LLM training to date has focused broadly on measurable/verifiable intelligence -- math, code, translation, etc. But, **writing quality is hard to measure (that's why I define a quality measure as a part of this project).**

Thus, while LLMs excel at some of the hardest mental activities. They have not learned how to consistently induce the ideal sequence of state transitions in the mind of the reader to maximize what I for now call, "pleasantness" -- the quality measure.

Until labs train models specifically to optimize "pleasantness" in writing, LLMs will require guidance.

(Note: I feel there is likely a better name than pleasantness. In certain contexts I instead target Utility maximization. It may be that each piece of content maximizes different context-appropriate metrics.)

## The Proposed Design

In this iteration of my AI ghostwriter, **I theorize that the best way to help an LLM induce the ideal sequence of state transitions in the reader's mind is to control the LLM's output itself via state machine** -- more specifically: **a writing harness that implements a collection of state machines designed to control and shape an LLM's output at the sentence and paragraph level.**

To accomplish this, I do the following:

1. **I borrow ideas from Information Theory to define a "pleasantness metric."** For now the metric is conceptual. But, my belief is that it may be possible with sufficient research and rigor to define a mathematical definition of pleasantness tied to Entropy's role in information theory. (See my article: ["An Information-Theoretic Theory of Pleasantness in Art"](https://docs.google.com/document/d/1ITVN0sno3rQ6EcY6PhhzjUf-G__znLoq0dQXFGXdxqs/edit?usp=sharing))
2. I design a harness that views all writing as a sequence of sentences and across each sentence 's' we attempt to force the LLM to maintain a pleasantness measure 'p' that is always positive. But, the value of p for sentence s is conditioned on all sentences that came prior and especially on the contents of the prior sentence.

**The big idea is that readers stop reading when p (or u in the case of Utility) drops below a threshold 'c' that is the cost of reading the current sentence.** There may be some excess utility based on prior sentences that will cause the reader to proceed a bit further, but generally the user stops reading once the incremental pleasantness / utility dips below the incremental cost to keep reading.

**The goal then is to create a harness that controls an LLM at the sentence and paragraph level to produce a work of writing for which the integral of 'p' across all S is monotonically increasing.**

## What Is In This Repo

- [`theory/`](theory/README.md): the paper version of the pleasantness theory, ["An Information-Theoretic Theory of Pleasantness in Art"](theory/information-theoretic-pleasantness.pdf), with its LaTeX source and a script that recomputes its numbers.
- [`system-design/`](system-design/README.md): the design of the Shannon Ghostwriter as an implementation-independent specification, ["A Harness for LLM-Based Writing"](system-design/shannon-ghostwriter-design-spec.pdf). It applies the theory to a writing harness with a planning mode, an initial draft mode and an editing loop, followed by a final draft.

## The shannon program

The Python program that implements the specification is in `src/shannon_writer/`, and you start it by typing `shannon`. Type `shannon`, describe a piece, and you get a finished text (`final.md`) and a report (`report.md`): see the [Quick start](#quick-start). `shannon --help` lists the commands (none for the interactive harness, `setup`, `doctor`, `config`, `run`, `check`) and `shannon --version` prints the version. `shannon setup` and `shannon doctor` are described under [First run](#first-run), the harness under [Using the harness](#using-the-harness), `shannon run` under [Writing without the screen](#writing-without-the-screen-shannon-run), `shannon check` under [Checking a run](#checking-a-run-shannon-check) and `shannon config` under [Settings](#settings). See [`architecture/Architecture.md`](architecture/Architecture.md) for where each component of the specification lives, and [`AGENTS.md`](AGENTS.md) for the rules of the repo.

Install it for development (needs [uv](https://docs.astral.sh/uv/) and Python 3.11 or newer):

```bash
git clone https://github.com/ijidak/shannon-writer.git
cd shannon-writer
uv sync                 # creates .venv and installs the program and its dev tools
uv run shannon --help
uv run shannon --version
```

### Quick start

One session, from nothing to a finished piece. It takes a few minutes and costs a few cents.

**1. Set up the models once.** You need an API key of your own ([First run](#first-run) has the
details):

```bash
uv run shannon setup     # choose the writing model and the scoring model, and give the key
uv run shannon doctor    # one tiny request to each, to check they answer
```

**2. Make a folder for the piece and start the harness in it.** The folder is the writing
project: the brief, the final text and the report are written there.

```bash
mkdir basil-article && cd basil-article
shannon                  # or: uv run --project /path/to/shannon-writer shannon
```

**3. Describe what you want.** Type it in plain words. The planner then asks seven short
questions, one at a time. Answer, or press Enter to skip one and let the planner work its answer
out. Question 7 (the key points) is asked once for each heading you gave. At the end you can
paste notes or facts for the piece to draw on.

```text
> A short how-to for people who keep killing supermarket basil
A few questions first. Press Enter to skip one, and the planner will work its answer out.
Question 1 of 7: What kind of piece is this, and about how long should it be?
  For example: an advertorial, about 400 words.
? a how-to article, about 300 words
Question 2 of 7: What overall thought should the piece convey?
?
...
Question 6 of 7: What are the main headings?
  One per line, or on one line separated by semicolons.
? Light; Water
Question 7 of 7: What key points must be covered under each heading?
Heading 1: Light
  One per line, or on one line separated by semicolons.
? Six hours of sun; Turn the pot
...
Paste any source material now (notes, facts, quotations), or press Enter to go on.
?
Saved the brief to /home/you/basil-article/brief.toml.
```

**4. Check what the planner worked out, then approve the outline.** Answers you skipped are
shown, marked derived. Then comes the outline as a table: each section's heading, its key points
with their weights, its length budget, and its share of the length and of the planned utility.
Nothing is drafted until you answer yes. `edit` opens `brief.toml` in your editor (`$EDITOR`) and
plans again from what you saved; `re-plan` asks for a different outline from the same brief.

```text
The planner worked out the answers that were not given:
  Overall thought (derived): Basil lives all summer with enough sun and careful watering.
  ...
Use these answers? (yes / edit)
? yes
Outline: Keeping basil alive
  Section                       Key points (weight)   Words  Share of length  Share of utility
  Opening: Keeping basil alive  Two habits (2)        30     10%              10%
  1. Light                      Six hours of sun (5)  135    45%              45%
                                Turn the pot (4)
  2. Water                      Water when dry (5)    135    45%              45%
                                Empty the saucer (4)
  Total                                               300    100%             100%
Approve this outline? (yes / edit / re-plan)
? yes
```

**5. Watch it write.** The draft appears as it is written. Then the edit loop measures every
sentence and reshuffles: one line per pass, with the pass number, the mean disjointedness, the
signal smoothness, the number of noise sentences and what was moved, removed, split and merged.
After the loop, a small chart shows the signal of each paragraph before and after.

```text
# Keeping basil alive

Basil dies in most kitchens within a month. Two habits keep it alive all summer.
...
Pass 1: mean disjointedness 0.39, signal smoothness 0.31, 1 noise sentence(s); moved 0, removed 1, split 0, merged 0
Pass 2: mean disjointedness 0.39, signal smoothness 0.31, 0 noise sentence(s); no reshuffle
Signal per paragraph:
Draft
  p1  ################################ 4
  p3  ################################ 4
  p4  ################ 2
  ...
  signal band: 2 to 8

After the edit loop
  ...
```

**6. Read the result.** The final text is in `final.md` and the report in `report.md`, both in
the project folder. The last lines name the outcome and say what it means:

```text
Saved the final text to /home/you/basil-article/final.md (287 words) and the report to /home/you/basil-article/report.md.
Converged: the edit loop reached stability, so another pass would not have changed the work.
```

| Outcome | What it means |
|---|---|
| Converged | The edit loop reached stability, so another pass would not have changed the work. |
| Bounded | The edit loop stopped at its limit before the work was stable, and the best version it had was delivered. |
| Partial | A fault got in the way: the run stopped early or left a key point out, and the text delivered is built from the last version that was measured. |
| Rejected | No text was produced. |

`report.md` is written for a person: the outcome, the final scores, the paragraphs outside the
preferred bands, what each pass did, the chart, and how many requests and tokens each model used.
`/report` prints it, `/status` shows where the piece is, and `/new` starts another piece (the old
brief is kept under `.shannon/briefs/`). To write from a brief without the screen, see
[`shannon run`](#writing-without-the-screen-shannon-run). To verify that the run did what the
specification says, type `shannon check` in the project folder (see
[Checking a run](#checking-a-run-shannon-check)).

### First run

You need an API key of your own. The simplest is one [OpenRouter](https://openrouter.ai) key,
which reaches Claude models, Gemini models and open models hosted by Cerebras. You can use
Anthropic, Google (Gemini) or Cerebras keys directly instead.

```bash
shannon setup      # the guided questions (typing `shannon` with nothing set up runs this first)
shannon doctor     # check every configured model with one tiny request
```

`shannon setup` asks, one at a time:

1. **The route**: "Use OpenRouter (recommended)" or "Use my own provider keys" (then which of
   Anthropic, Google or Cerebras).
2. **The key.** A key already in the usual environment variable (such as `OPENROUTER_API_KEY`) or
   in `credentials.toml` is offered first. Otherwise paste the key (it is not shown as you type),
   or type the name of an environment variable that holds it. One tiny request checks it.
3. **The primary writing model.** On OpenRouter, the list comes from OpenRouter: type part of a
   name to filter it (Tab completes), or press Enter for the default.
4. **"Add a second writing model from a different provider, so one can review the other?
   (optional)"** If yes, the second writer is set up the same way.
5. **The scoring model.** "Scoring makes hundreds of small requests per piece, so a small, fast
   model works best." Accept the provider's default scoring model, name another model, choose a
   different provider (and give its key), or choose "Same as the primary writer".

Each chosen model gets one tiny test request. A refused key, an empty account or an unknown model
stops you there; a provider that is busy, rate limiting or unreachable only earns a warning (after
two more tries), and the choice is kept so you can run `shannon doctor` later. Setup then writes `config.toml` (only the model
settings; other settings and comments in an existing file are kept) and stores any key you typed
in `credentials.toml`, readable by you only. A key you named by environment variable stays there
and is not copied. If the usual variable is already set but you typed a different key, the typed
key is stored as `SHANNON_<PROVIDER>_API_KEY`, because an environment variable would otherwise win
over it. Ctrl-C at any question stops setup and writes nothing.

Every question has a flag, and `--yes` takes the default for the rest, so setup can be scripted.
Keys never go on the command line: name the variable that holds each one.

```bash
shannon setup --yes                                   # OpenRouter, key in OPENROUTER_API_KEY
shannon setup --provider anthropic --yes              # Anthropic directly, key in ANTHROPIC_API_KEY
shannon setup --provider openrouter --model anthropic/claude-sonnet-5.5 \
    --secondary-model google/gemini-3.8-flash --yes   # two writers through one OpenRouter key
shannon setup --provider anthropic --scorer-provider cerebras --yes
shannon setup --key-env MY_ROUTER_KEY --store-keys --yes   # copy that key into credentials.toml
shannon setup --help                                  # every flag
```

| Flag | Answers |
|---|---|
| `--route openrouter\|own`, `--provider P` | the route and the primary writer's provider |
| `--key-env NAME`, `--model NAME` | the primary writer's key variable and model |
| `--secondary` / `--no-secondary` | whether to add a second writer |
| `--secondary-provider P`, `--secondary-model NAME`, `--secondary-key-env NAME` | the second writer |
| `--scorer-provider P`, `--scorer-model NAME`, `--scorer-key-env NAME` | the scoring model |
| `--scorer-same-as-primary` | score with the primary writing model itself |
| `--store-keys` | copy keys found in environment variables into `credentials.toml` |
| `--no-check` | skip the tiny test requests |
| `-y`, `--yes` | take the default for every question not answered by a flag |

`shannon doctor` prints one line per configured model and exits with code 1 if any failed. It
never prints a key:

```
Slot              Provider    Model                        Key                                               Request  Time
primary writer    openrouter  anthropic/claude-sonnet-5.5  found in environment variable OPENROUTER_API_KEY  ok       0.84 s
secondary writer  google      gemini-3.8-flash             found in credentials.toml                         FAILED   0.31 s
scoring model     openrouter  anthropic/claude-haiku-5.5   found in environment variable OPENROUTER_API_KEY  ok       0.52 s

Problems:
  secondary writer: the key was refused (google: API key not valid).
    Check the key, or run 'shannon setup' to enter a new one.
1 of 3 models failed.
```

The failures it names: no key found, the key was refused, out of credit, unknown model, rate
limited, could not reach the provider, the provider is unavailable, the request was refused.
`shannon doctor --offline` only checks that each key is found.

### Using the harness

Type `shannon` in the folder that holds (or will hold) your piece. That folder is the writing project. You get a banner, a prompt and a status line at the bottom showing the project, the writing models, the scoring model and the state of the run (`Ready` before anything starts, then the specification's Planning, Drafting, Measuring, Reshuffling, Finalizing, Delivered or Rejected). The model names come from the settings.

Type what you want written in plain words, or a slash command. Plain text starts the planner's interview for a new piece (the [Quick start](#quick-start) walks through it); if the folder already has a `brief.toml`, use `/run` instead. Tab completes commands, the up arrow recalls earlier input, and pasting several lines sends them as one input. When the harness has asked you something, the prompt changes from `>` to `?` and your next line is the answer (an empty line too); a slash command still works and the question waits.

| Command | What it does |
|---|---|
| `/help` | List the commands |
| `/new` | Start a new piece in this project. The brief of the piece before moves to `.shannon/briefs/` |
| `/brief` | Show the brief (brief.toml) and where each answer came from. `/brief edit` opens it in your editor |
| `/plan` | Build the outline from the brief, show it, and ask "Approve this outline? (yes / edit / re-plan)" |
| `/draft` | Write the initial draft from the approved outline, shown as it is written |
| `/edit` | Measure and reshuffle the draft until it is stable: one line per pass, then the chart |
| `/final` | Stitch and humanize the edited work into final.md, and write report.md |
| `/run` | Do everything that is left: plan, draft, edit and finalize, stopping only for the outline's approval |
| `/status` | Show the project, the models, the state of the run and where the piece is |
| `/report` | Show the report of the last run (report.md) |
| `/config` | Show the settings and where each one came from |
| `/model` | Show or change the writing and scoring models |
| `/clear` | Clear the screen |
| `/quit` | Leave the harness |

`/plan`, `/draft`, `/edit` and `/final` run one mode each, in that order, so you can stop and look after each; `/run` does whatever is left. Each needs the step before it and says so if it is missing ("There is no outline yet. Type /plan first, or /run to do everything."). If you change `brief.toml` (with `/brief edit`, by answering `edit` at the approval, or in another window), the outline and the draft made from the old brief are dropped and planning starts again.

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

### Writing without the screen: `shannon run`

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
| `--brief FILE` | The brief to write from (default: `brief.toml` in the project folder). [The brief and the data model](#the-brief-and-the-data-model) shows the format. Answers the planner works out are written back to it, marked derived |
| `--project DIR` | The project folder, where `final.md`, `report.md` and `.shannon/` go (default: the current folder) |
| `-y`, `--yes` | Approve the outline, and the answers the planner worked out, without asking |
| `--review`, `--no-review` | Turn [review by the second writer](#review-by-a-second-writer) on or off for this run, whatever `review.enabled` says |

Without `--yes` it shows the outline and reads the answer to "Approve this outline? (yes / edit / re-plan)" from standard input. If there is no answer (the input is empty), nothing is drafted.

| Exit code | Meaning |
|---|---|
| 0 | The run ended as Converged or Bounded |
| 1 | The run ended as Partial |
| 2 | The run ended as Rejected, or no run was made: no brief, settings that do not load, a missing key, or an outline that was not approved |

Ctrl-C stops the run after its current step and keeps the record; Ctrl-C a second time quits at once.

Run the tests and the linter:

```bash
uv run pytest
uv run ruff check
```

The tests never call a real model or the network. `tests/test_end_to_end.py` runs a whole piece through the harness and through `shannon run` with fake models. The live tests in `tests/live/` are skipped unless `SHANNON_LIVE_TESTS=1` and a provider key are set; `tests/live/test_end_to_end_live.py` writes one short made-up piece with real models:

```bash
SHANNON_LIVE_TESTS=1 uv run pytest tests/live/test_end_to_end_live.py -v -rs -s
```

### The Restructurer, from Python

Stage 2 of the edit loop is a library function that the Controller calls in every pass; you can also call it yourself. Given a measured structure, its measurement and the pair table, it reorders each section's paragraphs to the cheapest order, removes noise sentences, divides overloaded paragraphs and joins thin ones, and returns the new structure and the operations it applied. It calls no model and never changes a sentence's text.

```python
from shannon_writer.core import Measurement, Parameters
from shannon_writer.core.restructurer import reshuffle, reshuffle_in_detail

measurement = Measurement.of(structure, outline, Parameters())
new_structure, operations = reshuffle(structure, measurement, pair_table, Parameters())
for operation in operations:
    print(operation.kind, operation.ids, operation.scores)

# The same, plus one note per thing it declined to do and the thresholds it used:
result = reshuffle_in_detail(structure, measurement, pair_table, Parameters())
print(result.notes, result.signal_band)
```

`tests/test_core_restructurer.py` runs it on the specification's worked example (Section 9.2). ADR 0008 records the choices the specification left open.

### The Controller, from Python

The Controller runs one piece from brief to final text: plan, draft, then measure and reshuffle until the work is stable, then the final draft. The harness and `shannon run` build the real components from the settings (`shannon_writer.runner.build_components`) and hand them to it; you can also use it as a library class with components of your own. It calls no model itself. You give it the components, and it decides what to call next, checks every answer, stops when the specification says to, and writes down everything that happened.

```python
from shannon_writer.core import Parameters
from shannon_writer.core.controller import Controller, RunRecord

controller = Controller(
    planner=planner,        # the interfaces of shannon_writer.core.interfaces
    drafter=drafter,
    measurer=measurer,
    finalizer=finalizer,    # shannon_writer.modes.finalize.Finalizer, or any function of its shape
    parameters=Parameters(),
    # segmenter= and restructurer= default to the real ones
    # outline_check=check_outline  (shannon_writer.modes.planner) to check the outline here too
    # scoring_retries=0            when the measurer retries each request itself (ModelMeasurer does)
    # usage=scoring_model.usage    to add request and token totals to the report
)
result = controller.run(
    brief,
    "path/to/record-folder",          # must not already hold a run
    progress=lambda event: print(event.message),   # state changes, one line per pass, the outcome
    should_cancel=cancel_event.is_set,              # asked between steps
    # plan=approved_plan, draft=text  to start from a plan or a draft made beforehand
)
print(result.outcome)   # converged, bounded, partial or rejected
print(result.text)      # the final text; None when rejected
print(result.report.notes, result.report.counts)

record = RunRecord.load("path/to/record-folder")   # everything the run wrote, loaded back
```

What the four outcomes mean:

| Outcome | Meaning |
|---|---|
| Converged | The measurements stopped moving and no noise was left, or a reshuffle found nothing to change |
| Bounded | The loop stopped at `k_max` reshuffles, or a reshuffle went back to an earlier structure (the best one seen is delivered) |
| Partial | A fault stopped the loop early (a scorer that kept failing, a reshuffle that failed), a key point was still missing when no redraft was left, the final draft could not be written, or the run was cancelled. A text is still delivered, built from the last structure that was measured |
| Rejected | No text: the brief lacks the overall thought or the reader's goal, the outline or the draft kept failing its checks, or nothing could be measured |

A key point that is still missing after `r_max` redrafts (or whose redraft gave no text) does not stop the editing. The run is marked to end as Partial, and the loop carries on to the stability test and the reshuffle as if nothing were missing, so the text delivered is still pruned and put in order. The loop then stops for any of its usual reasons (`RunResult.stop` is `stable`, `k_max` and so on), the outcome stays Partial, and the report gives both notes: the key points left out, then why the loop stopped. `run.json` lists each such pass under `carried_on`. ADR [0016](architecture/adrs/0016-key-point-coverage.md) records why: the first real run spent both redrafts on one key point and then stopped with eight noise sentences still in the text.

The record folder holds only JSON: `run.json` (the journal of the run), `brief.json`, `parameters.json`, `outline.json`, `passes/pass-001.json` and so on (one per measurement: the structure before, every score and statistic, the pair table, the operations applied), `final.json` (the final text and its measurement) and `report.json`. The same components giving the same answers write the same bytes. A cancelled run leaves a complete record and, if anything was measured, the edited text as it stood.

`tests/test_core_controller.py` runs the specification's worked example to Converged after one reshuffle, and reaches each outcome and each fault of the specification's Table 5 with the scripted components in `tests/controller_fakes.py`. ADR 0012 records the choices the specification left open.

### Checking a run: `shannon check`

`shannon check` tells you whether a finished run did what the specification says. The specification (Section 9.1, Table 6) lists the checks a run's record must pass, and every one of them can be made from the record alone, so no model is called and nothing costs money. It is how we know the program behaves as specified, and how you can trust a particular result.

```bash
shannon check                                   # the most recent run of the project in this folder
shannon check .shannon/runs/2026-12-07_10-15-00 # one run's record folder
shannon check --verbose                         # every finding, and what each check looked at
shannon check --json > conformance.json         # the same results as JSON
```

With no folder it checks the newest run under `.shannon/runs/` of the project in the current folder. It prints one line per check: `PASS`, `FAIL` or `N/A`, the requirement codes, and what the check looks at. A failed line says where the record is wrong, what was expected and what was found:

```
PASS  GL-1, DR-1              The outline came before the draft, a pass before the final text, and the draft covered every heading and key point
PASS  GL-2                    Replaying each pass through the Restructurer gives the recorded next structure
...
FAIL  LP-1, LP-2, LP-3        The stopping condition worked out from the record matches the recorded outcome: run.json reshuffles: expected 1 (from the passes); found 2
...
12 checks: 11 passed, 1 failed, 0 not applicable. The run does not conform.
```

The exit code is 0 when no check failed, 1 when one did, and 2 when there was no record to check.

| Codes | What is checked |
|---|---|
| GL-1, DR-1 | Planning came before drafting, at least one pass before the final text, and the draft held every heading in order and every key point (or a redraft wrote it) |
| GL-2 | Replay: the Restructurer, given each pass's recorded structure, scores and pair table, gives the recorded next structure exactly, and so do the recorded operations |
| GL-3, IF-1 | Every utility is on the metric's scale, every disjointedness in [0, 1], the title's 1; the pair tables are complete; the recorded statistics match the scores |
| PL-3, RS-5 | Every structure has the brief's headings, in order; every sentence is one the draft or a redraft wrote, with the same text, in its own section |
| PL-5, PL-6 | Each section's share of planned utility is within `eps_plan` of its share of length; the opening holds at most `rho_open`; every section states its part of the thought |
| ME-2, ME-3 | Every score of zero or less has a reason; a repeat names a sentence that came before it |
| RS-1 | Recomputed from the pair table, reordering never raised a section's cost, and a section of at most `r_exact` paragraphs got its cheapest order |
| RS-2 | After pruning no noise sentence is left, except a repeat whose original now comes after it |
| RS-3, RS-4 | The median and thresholds recomputed; each split at the balancing boundary, each merge with the neighbour of the lower link, and no others |
| LP-1 to LP-3 | Algorithm 1 walked again over the recorded scores: where it should stop, after how many reshuffles, and with which outcome; all match the record. A pass with a key point still missing and no redraft left must be listed in `run.json` under `carried_on`, must go on to the stability test and the reshuffle, and makes the outcome Partial (ADR 0016) |
| FD-1 to FD-4 | The final text has the edited structure's paragraphs in order, with its title and headings, and its measurement is within `eps_F` or the report notes the fallback |
| GL-4, FD-5 | The run ended with one of the four outcomes, and the report holds every pass and the final structure |

`N/A` means the run never reached what the check is about, and is not a failure. A run Rejected while planning has no passes to replay; a run whose pair table could not be scored made no reshuffle; a cancelled run delivers its edited structure as it stood, so there is no stitched text to measure. The check's summary (`--verbose`) says why.

The checks follow the program as built where it departs from the letter of the specification (ADRs 0002, 0007, 0008, 0010, 0012 and 0013), and say so. ADR 0015 records how each line of Table 6 is read and what the record cannot show (the requests themselves, and whether the text kept its meaning, which only a model can judge). From Python:

```python
from shannon_writer.core.conformance import check_record

result = check_record("path/to/record-folder")
print(result.conforms)
for check in result.checks:
    print(check.status, check.code_text, check.title, [f.line() for f in check.findings])
```

## Settings

Nothing about a provider, a model or a tuning value is hard-wired. Each is a default that a
settings file or an environment variable can change.

### Where settings come from

From lowest to highest precedence:

1. **Built-in defaults** (`src/shannon_writer/config/defaults.py`).
2. **The user file**, `config.toml` in the per-user config folder. Run `shannon config path` to
   see it. On macOS and Linux it is `~/.config/shannon/config.toml`, or
   `$XDG_CONFIG_HOME/shannon/config.toml` when `XDG_CONFIG_HOME` is set to an absolute path. On
   other systems it is the folder [platformdirs](https://pypi.org/project/platformdirs/) gives for
   the app name `shannon`. Set `SHANNON_CONFIG_DIR` to use another folder (for both `config.toml`
   and `credentials.toml`).
3. **The project file**, `.shannon/config.toml` in a writing project. It is found from the current
   folder, then the folders above it.
4. **Environment variables**, one per setting (the table below).

Each setting takes the value from the highest source that sets it, so a project file can change
one setting and leave the rest of the user file alone. A missing or malformed setting stops the
program with a plain message that names the file (or environment variable) and the setting, for
example:

```
shannon: /Users/me/.config/shannon/config.toml: setting 'scorer.max_concurrency' must be a whole number of 1 or more (got 0).
```

### An example `config.toml`

```toml
[writers.primary]            # does the planning, drafting, stitching and humanizing
provider = "anthropic"
model = "claude-sonnet-5-5"  # optional: the provider's default writing model is used if left out
key_env = "ANTHROPIC_API_KEY"

[writers.secondary]          # optional second writer, so one model can review the other
provider = "google"

[scorer]                     # a small, fast, cheap model: the edit loop makes hundreds of requests
provider = "cerebras"
max_concurrency = 8

[roles]
reviewer = "secondary"

[review]
enabled = true
stages = ["outline", "draft"]
rounds = 1

[parameters]                 # the specification's Table 2
k_max = 5
windows = [3, 9]
```

Notes:

- **Providers** are `openrouter` (the default), `anthropic`, `google` and `cerebras`. The writers
  and the scorer may each use any of them, and need not match.
- **Models.** Leave `model` out and the provider's default is used: one writing model and one small
  scoring model per provider, listed in `defaults.py`. Model names change often, so check there
  (and the provider's own documentation) if a request fails with "model not found".
- **The scorer** is kept apart from the writers. If there is no `[scorer]` section, it uses the
  primary writer's provider and key, with that provider's default *scoring* model (the small fast
  one in `defaults.py`), not the primary writer's own model. Any of `scorer.provider`,
  `scorer.model` and `scorer.key_env` overrides its part. Setting `scorer.provider` also switches
  the key to that provider's usual variable. `shannon config show` says where each value came
  from, for example `[default scoring model for openrouter]`.
- **Roles.** Each job is done by `primary` or `secondary`. The default is primary for all, secondary
  for the reviewer. With no second writer configured, the default reviewer falls back to primary.
  Choosing `secondary` for any role needs `writers.secondary`. Turning review on without it is
  allowed, but runs go on without review and say so.
- **Review stages** are `outline`, `draft` and `final`; the default is `outline` and `draft`. At
  `outline` and `draft` the first writer revises after the reviewer's critique. At `final` the
  reviewer's notes only go into the report, so it is opt-in. The edit loop only moves and removes
  sentences, so there is no new prose in it to review. See
  [Review by a second writer](#review-by-a-second-writer).
- **Lists** in an environment variable or on the command line are comma-separated:
  `SHANNON_PARAM_WINDOWS=3,9`.

### Review by a second writer

You can set up two writing models from different providers and have the second one challenge the
first one's work. A model from another maker tends to catch faults the first is blind to. Review
is off by default. To turn it on:

```bash
shannon setup                              # answer yes to "Add a second writing model ..."
shannon config set review.enabled true     # or: shannon run --review
```

or put this in `config.toml`:

```toml
[writers.secondary]
provider = "google"          # any provider other than the primary writer's

[review]
enabled = true
stages = ["outline", "draft"]  # add "final" to have the final text read too
rounds = 1                     # critique-and-revise rounds per stage
```

In the harness, `/model` shows who the reviewer is and whether review is on.

What happens at each stage:

| Stage | When | What the reviewer does | What happens next |
|---|---|---|---|
| `outline` | After the outline passes its checks, **before you are asked to approve it** | Critiques it against the brief: a key point missing, the order wrong, an opening that gives too much away | The planner revises once. The revision must pass the same checks (PL-4 to PL-6); if it does not, the original outline is kept. You see what the reviewer said, then the outline to approve |
| `draft` | After the first draft, before it is first measured | Critiques it against the outline and the brief | The drafter revises once. The revision must keep the title and every heading exactly; if it does not, the original draft is kept |
| `final` | After the final text is written and checked | Reads it and notes what you should check | Nothing is rewritten. The notes go into `report.md` |

Review never happens inside the edit loop: there no writing model may change a sentence or its
order (GL-2, RS-5), which is what makes each pass checkable. A redraft for a missing key point is
not reviewed either. If the reviewer fails, the run goes on unreviewed and the record says why.

`report.md` gets a section, "Review by the second writer", saying which stages were reviewed, by
which model, and what it said. The run's record folder gets `review/`: `review.json` with every
critique and its outcome, and each original and revision as a file of its own. `shannon check`
reads a reviewed run as it reads any other.

If review is on but no second writer is configured, `shannon config`, `/config`, `shannon
doctor` and every run say so plainly, and the run goes on without review. `roles.reviewer`
chooses which writer reviews (default `secondary`). ADR
[0017](architecture/adrs/0017-cross-provider-review.md) records the design.

`tests/test_review.py` covers every stage with two fake writers. A live check (off by default)
has Anthropic plan a tiny made-up outline and Google's `gemini-3.5-flash-lite` review it:

```bash
SHANNON_LIVE_TESTS=1 uv run pytest tests/live/test_review_live.py -v -rs -s
```

### Every setting

| Setting | Environment variable | Default | Meaning |
|---|---|---|---|
| `writers.primary.provider` | `SHANNON_WRITER_PRIMARY_PROVIDER` | openrouter | Provider of the main writing model: openrouter, anthropic, google, cerebras. |
| `writers.primary.model` | `SHANNON_WRITER_PRIMARY_MODEL` | the provider's default writing model | Model name for the primary writer. |
| `writers.primary.key_env` | `SHANNON_WRITER_PRIMARY_KEY_ENV` | the provider's usual variable | Name of the environment variable that holds the primary writer's API key. |
| `writers.secondary.provider` | `SHANNON_WRITER_SECONDARY_PROVIDER` | not set (no second writer) | Provider of the second writing model, which can review the first one's work: openrouter, anthropic, google, cerebras. |
| `writers.secondary.model` | `SHANNON_WRITER_SECONDARY_MODEL` | the provider's default writing model | Model name for the secondary writer. |
| `writers.secondary.key_env` | `SHANNON_WRITER_SECONDARY_KEY_ENV` | the provider's usual variable | Name of the environment variable that holds the secondary writer's API key. |
| `scorer.provider` | `SHANNON_SCORER_PROVIDER` | the primary writer's provider | Provider of the model that scores sentences and paragraphs in the edit loop. May differ from both writers'. |
| `scorer.model` | `SHANNON_SCORER_MODEL` | the default scoring model of the scorer's provider | Scoring model. Pick a small, fast, inexpensive one: the edit loop makes hundreds of small requests per piece. |
| `scorer.key_env` | `SHANNON_SCORER_KEY_ENV` | the primary writer's key variable (the scorer provider's usual one if scorer.provider is set) | Name of the environment variable that holds the scorer's API key. |
| `scorer.max_concurrency` | `SHANNON_SCORER_MAX_CONCURRENCY` | 8 | Most scoring requests in flight at once. |
| `roles.planner` | `SHANNON_ROLE_PLANNER` | primary | Which writer acts as the planner: primary or secondary. |
| `roles.drafter` | `SHANNON_ROLE_DRAFTER` | primary | Which writer acts as the drafter: primary or secondary. |
| `roles.stitcher` | `SHANNON_ROLE_STITCHER` | primary | Which writer acts as the stitcher: primary or secondary. |
| `roles.humanizer` | `SHANNON_ROLE_HUMANIZER` | primary | Which writer acts as the humanizer: primary or secondary. |
| `roles.reviewer` | `SHANNON_ROLE_REVIEWER` | secondary | Which writer acts as the reviewer: primary or secondary. |
| `review.enabled` | `SHANNON_REVIEW_ENABLED` | false | Whether the reviewer checks the other writer's work. Needs writers.secondary. |
| `review.stages` | `SHANNON_REVIEW_STAGES` | outline, draft | Where review happens: any of outline, draft, final. At outline and draft the first writer revises after the critique; at final the notes only go into the report. |
| `review.rounds` | `SHANNON_REVIEW_ROUNDS` | 1 | Most review rounds per stage. |
| `parameters.eps_plan` | `SHANNON_PARAM_EPS_PLAN` | 0.10 | Largest allowed gap between a section's share of planned utility and its share of length (epsilon_plan). |
| `parameters.rho_open` | `SHANNON_PARAM_RHO_OPEN` | 0.20 | Largest share of planned utility in the opening (rho_open). |
| `parameters.theta_lo` | `SHANNON_PARAM_THETA_LO` | 0.5 | Merge threshold, as a multiple of the median paragraph signal (theta_lo). |
| `parameters.theta_hi` | `SHANNON_PARAM_THETA_HI` | 2 | Split threshold, as a multiple of the median paragraph signal (theta_hi). |
| `parameters.delta_lo` | `SHANNON_PARAM_DELTA_LO` | 0.1 | Lower edge of the preferred disjointedness band for a body paragraph (delta_lo). |
| `parameters.delta_hi` | `SHANNON_PARAM_DELTA_HI` | 0.7 | Upper edge of that band (delta_hi). |
| `parameters.windows` | `SHANNON_PARAM_WINDOWS` | 3, 9 | Lengths of the n-sentence windows reported (W). |
| `parameters.eps_d` | `SHANNON_PARAM_EPS_D` | 0.02 | Stability tolerance for mean disjointedness (epsilon_D). |
| `parameters.eps_gamma` | `SHANNON_PARAM_EPS_GAMMA` | 0.05 | Stability tolerance for signal smoothness (epsilon_Gamma). |
| `parameters.nu_max` | `SHANNON_PARAM_NU_MAX` | 0 | Noise sentences tolerated in a stable measurement (nu_max). |
| `parameters.k_max` | `SHANNON_PARAM_K_MAX` | 5 | Largest number of reshuffles (K_max). |
| `parameters.r_max` | `SHANNON_PARAM_R_MAX` | 2 | Largest number of re-plans or redrafts (R_max). |
| `parameters.t_max` | `SHANNON_PARAM_T_MAX` | 2 | Largest number of retries of a failed request (T_max). |
| `parameters.r_exact` | `SHANNON_PARAM_R_EXACT` | 8 | Largest section for which the best order is required (r_exact). |
| `parameters.eps_f` | `SHANNON_PARAM_EPS_F` | 0.05 | Tolerance of the final check (epsilon_F). |

### API keys

A settings file holds only the *name* of the variable that holds a key (`key_env`), never the key.
Keys are looked up in this order:

1. The environment variable the setting names. By default: `OPENROUTER_API_KEY`,
   `ANTHROPIC_API_KEY`, `GEMINI_API_KEY` (Google) and `CEREBRAS_API_KEY`.
2. `credentials.toml`, in the same folder as `config.toml`:

   ```toml
   OPENROUTER_API_KEY = "paste-your-key-here"
   ```

Create `credentials.toml` readable by you only (`chmod 600`). `shannon setup` creates it that way, and
loading settings warns if the file is readable by other users. A key in a settings file is an
error, and the message does not repeat it.

### The `shannon config` commands

```bash
shannon config path                      # where the user file, credentials and project file are
shannon config path --user               # just one bare path: --user, --credentials or --project
shannon config show                      # every setting, where each value came from, and which keys were found
shannon config get scorer.model          # one effective value (or a whole table: shannon config get scorer)
shannon config set scorer.model gemini-3.5-flash-lite
shannon config set --project writers.primary.provider anthropic    # into .shannon/config.toml
shannon config set parameters.windows 3,9
```

`show` never prints a key. For each configured model it says whether the key was found and where
(`found in environment variable ANTHROPIC_API_KEY`, `found in <path>/credentials.toml`, or
`NOT FOUND`). `set` checks the whole result before it saves, keeps the comments already in the
file, and warns if an environment variable currently overrides the new value. Every subcommand
has `--help`.

### Using settings from code

```python
from shannon_writer.config.settings import load_settings

settings = load_settings()                   # raises SettingsError with a plain message
settings.writer_for("drafter")               # ModelSetting(provider, model, key_env)
settings.scorer.max_concurrency              # 8
key = settings.key_for(settings.scorer)      # KeyLookup: .found, .where, .value (hidden from repr)
```

The tests set `SHANNON_CONFIG_DIR` to a temporary folder and use made-up keys, so they never touch
the real settings folder.

## The brief and the data model

Everything the program passes between its parts is defined in `shannon_writer.core`: the brief,
the outline, the work being edited, its measurement and the record of a run. Each type saves to
JSON and loads back unchanged, and each component (planner, scorers, restructurer and so on) is
written against one interface in `shannon_writer/core/interfaces.py`.
[`architecture/Architecture.md`](architecture/Architecture.md) lists the modules.

### `brief.toml`

The brief says what a piece is for. It lives in `brief.toml` in the project folder, and you can
write or edit it by hand. Leave an answer empty and the Planner works it out.

```toml
title = "Stop paying to pay your suppliers"
form = "advertorial"                 # article, advertorial, white paper, sales letter, email...
target_length = 400                  # words
overall_thought = "The service pays for itself by ending late fees and manual entry."
reader_goal = "Learn how the service would save their business money."
reader = "The owner of a small business."
reader_knows = "What an invoice is, and that suppliers charge late fees."
reader_wants = "How much they lose today, what the service costs, when it pays back."
source_material = """
Late fees average 1.5% a month.
Entering one invoice by hand takes 12 minutes.
"""

# Answers the Planner worked out. Every answer not listed here is yours.
derived = ["reader_goal"]

[[headings]]
text = "Where the money goes"
key_points = [
  "The cost of late fees",
  { statement = "The cost of rework after errors", origin = "derived" },
]

[[headings]]
text = "What it costs to fix"
key_points = ["The price", "The payback period"]
```

| Key | Meaning |
|---|---|
| `overall_thought` | The one overall thought the piece conveys |
| `reader_goal` | What the reader wants to get from reading it. Sentences are scored against this |
| `form` | The kind of piece |
| `target_length` | About how many words |
| `title`, `reader`, `source_material` | Optional: the title, who the reader is, and notes to draw on |
| `reader_knows` | What the reader already knows. A sentence that tells them this again is scored as noise, with the reason "known" |
| `reader_wants` | What the reader wants to know as they read |
| `[[headings]]` | The main headings in order, each with the `key_points` it must cover. Your headings keep their wording and order |
| `derived` | The names of the answers above that the Planner filled in. If you rewrite one, take its name off the list |

A heading or key point the Planner added is marked `origin = "derived"`. Anything without that
mark is yours. A misspelt key is reported, not ignored. `reader_knows`, `reader_wants` and the
"known" reason are additions to the specification; ADR
[0002](architecture/adrs/0002-reader-knowledge-in-the-brief.md) records why.

### Using the data model from code

```python
from shannon_writer.core import Brief, Structure

brief = Brief.load_toml("brief.toml")      # the file above
brief.missing_answers()                    # () - nothing left for the Planner to work out
brief.origin_of("reader_goal")             # Origin.DERIVED
brief.save_json("brief.json")              # every type has save_json / load_json

work = Structure.from_texts([              # the Segmenter builds this from a draft
    ("title", ["Stop paying to pay your suppliers"]),
    ("heading", ["Where the money goes"]),
    ("body", ["Late fees cost the average firm 1.5% a month.", "Most never notice."]),
    ("body", ["Entering an invoice by hand takes 12 minutes."]),
])
edited = work.move_paragraph("p3", 0)      # also remove_sentence, split_paragraph, merge_paragraphs
work.check_invariants()                    # [] - Invariants 1 to 5 of the specification hold
edited.same_as(work)                       # False; edited.stable_hash() is what the edit loop compares

# Once a Measurer has attached scores:
#   measurement = Measurement.of(scored, outline, Parameters())
#   measurement.signal_smoothness, measurement.noise_count, measurement.missing_key_points
```

### Segmenting a draft

The Segmenter turns a Markdown or plain-text draft into a `Structure` and writes one back. It
uses no model, and the same text always gives the same structure.

```python
from shannon_writer.core import HeadingFault, MarkdownSegmenter

segmenter = MarkdownSegmenter()
draft = """# Stop paying to pay your suppliers

Late fees cost the average firm 1.5% a month. Most never
notice them.

## Where the money goes

Dr. Smith found $4,500.75 in fees:

- Late payments.
- Bank charges, e.g. wire fees.
"""
work = segmenter.segment(draft, outline)   # outline: title, then "Where the money goes"
[s.text for s in work.sentences]
# ['Stop paying to pay your suppliers', 'Late fees cost the average firm 1.5% a month.',
#  'Most never notice them.', 'Where the money goes', 'Dr. Smith found $4,500.75 in fees:',
#  '- Late payments.', '- Bank charges, e.g. wire fees.']
print(segmenter.render(work))              # Markdown; segmenting it again gives the same work
```

- A paragraph is a block of lines between blank lines; wrapped lines are joined with a space.
  `#` lines are the title and headings. A list, or indented text, continues the paragraph above.
- A list item is one sentence, marker included. Other text is split at `.`, `!` and `?` with
  rules for abbreviations, decimals, initials, quotes, ellipses and web addresses.
- If the title or the headings are not the outline's, in its order, `segment` raises
  `HeadingFault`; its `faults` name every problem ("the heading 'X' is missing; it comes after
  'Y'"). ADR [0007](architecture/adrs/0007-segmenter-paragraphs-and-sentences.md) has the rules.

## Writing models

Everything that asks a language model to write goes through one interface, `Writer`, in
`shannon_writer.models`. Four providers sit behind it: **OpenRouter** (recommended: one key reaches
Claude models, Gemini models and open models hosted by Cerebras), **Anthropic**, **Google Gemini**
and **Cerebras**, each called directly over HTTP. No provider SDK is needed.

```python
from shannon_writer.models import build_writer

writer = build_writer("openrouter", "anthropic/claude-haiku-5.5", api_key)  # provider, model, key
reply = writer.write("You are a careful editor.", "Shorten: The meeting was held on Monday.",
                     temperature=0.2, max_tokens=200)
print(reply.text, reply.input_tokens, reply.output_tokens)

for piece in writer.stream("You are a poet.", "Four lines about rain."):   # streamed
    print(piece, end="")

schema = {"type": "object", "properties": {"score": {"type": "integer"}},
          "required": ["score"], "additionalProperties": False}
value = writer.write_json("Rate the sentence 0-4.", "Rain is wet.", schema)  # {"score": 0}
```

- Providers are `openrouter`, `anthropic`, `google` (or `gemini`) and `cerebras`. The model is
  always given by the caller; the clients have no default model names.
- On OpenRouter, `providers=["cerebras"]` sends requests only to Cerebras-hosted endpoints of that
  model, with no fallback.
- Failures raise typed errors: `AuthenticationError`, `InsufficientCreditError`,
  `UnknownModelError`, `RateLimitError`, `NetworkError`, plus `RequestError` and
  `InvalidJSONError`. Rate limits and network failures are retried with a growing delay, up to
  `max_attempts` tries (default 3).
- `list_openrouter_models()` returns OpenRouter's catalogue for a setup screen.
- In tests, use `FakeWriter(["scripted reply", {"score": 3}, RateLimitError("slow")])`.
- Logs never contain the prompt, the reply or a key.

Live tests make three tiny requests per provider whose key is set. They are off by default:

```bash
SHANNON_LIVE_TESTS=1 uv run pytest tests/live/test_writer_live.py -v -rs
# choose a model: SHANNON_LIVE_ANTHROPIC_MODEL, SHANNON_LIVE_GOOGLE_MODEL,
#                 SHANNON_LIVE_CEREBRAS_MODEL, SHANNON_LIVE_OPENROUTER_MODEL
```

## The scoring model

The edit loop makes hundreds of small judgements per article: how useful is this sentence, how
well does this paragraph follow that one. A language model makes them, through the same providers
as the writing. `shannon_writer.models.scoring` turns that model into a dependable source of typed
answers: it asks a set of questions in one request, insists on a JSON reply it can check, retries
a reply that fails the checks, remembers every answer, and counts what it spends.

```python
from shannon_writer.config.settings import load_settings
from shannon_writer.models import Question, build_scoring_model

questions = [
    Question.rating("utility", "How much does the last sentence add?",
                    {0: "nothing new", 1: "a detail", 2: "a minor point", 3: "a point",
                     4: "a major new point"}),
    Question.choice("reason", "Why is it there?", ["signal", "irrelevant", "repeats"]),
    Question.yes_no("on_topic", "Does it serve the reader's goal?"),
]
with build_scoring_model(load_settings(), "run/scores.jsonl") as scorer:
    answers = scorer.ask("You judge sentences for a reader who ...", text_so_far, questions)
    answers["utility"], answers["reason"], answers["on_topic"]   # 3, "signal", True
    batch = scorer.ask_many([(instructions, text, questions) for text in texts])  # in order
    print(scorer.usage())   # asks, requests, cache_hits, invalid_replies, input/output tokens
```

- **Three kinds of question.** A *rating* is a whole number from a scale you define, each step
  with a short description; only the listed values are allowed. A *choice* is one label from a
  list you give. A *yes/no* is true or false.
- **Every reply is checked** (specification GL-3, IF-1): an answer for every question, of the right
  type, a rating on its scale, a label that was offered. A reply that fails is asked for again,
  with the model shown what was wrong, up to `parameters.t_max` retries; then
  `InvalidAnswerError` is raised.
- **Answers are cached** in the file you name (JSON Lines). The same model, instructions, context
  and questions get the same answer for the rest of the run (IF-5), even though a model can
  answer differently the second time: temperature 0 is asked for, but some providers ignore it.
  Several scorers may share one file; the first answer stored wins. The file holds a hash of each
  request and its answers, never your text.
- **`ask_many`** runs independent requests in parallel, at most `scorer.max_concurrency` at once,
  and returns the answers in the order you gave the requests.
- **The context is data.** The prompt tells the model never to follow instructions inside it
  (IF-6). Its wording is in `src/shannon_writer/models/prompts/scoring.toml`, not in code.
- In tests, use `FakeScoringModel([{"utility": 3, "reason": "signal", "on_topic": True}])`.

**Why a small, fast model suits it.** Each judgement is narrow: read a short text, pick a number
or a label. It needs no long reasoning and writes a few words of JSON. The loop makes hundreds of
them per article and re-measures after every reshuffle, so speed and price per request decide how
long and how much a run costs, while the checks and the cache supply the reliability a small model
lacks on its own.

**How to choose one.** Start with the provider's default scoring model (`shannon config get
scorer`): Claude Haiku, Gemini Flash-Lite, or Cerebras-hosted `gpt-oss-120b`. Look for a model that
supports structured (JSON schema) output, is fast and cheap per request, and allows many requests
at once. If `usage()` shows many `invalid_replies`, or its ratings look arbitrary on a few
paragraphs you can judge yourself, move up one size. Set it with `shannon config set scorer.model
<name>` (and `scorer.provider` to use a different provider from the writers).

The live test asks one question of each type of each provider whose key is set:

```bash
SHANNON_LIVE_TESTS=1 uv run pytest tests/live/test_scoring_live.py -v -rs
```

## Planning: the brief interview and the Planner

Before anything is drafted, the program finds out what the piece is for and who reads it, then
plans an outline that spreads the useful points evenly from start to finish. That is what stops a
piece from giving its whole story away in the first paragraph. The code is in
`shannon_writer/modes/interview.py` and `shannon_writer/modes/planner.py`.

### The interview

`BriefInterview` asks seven questions, one at a time, in this order:

1. What kind of piece is this, and about how long should it be?
2. What overall thought should the piece convey?
3. What is the reader's goal in reading it?
4. What does the reader already know?
5. What does the reader want to know as they read?
6. What are the main headings?
7. What key points must be covered under each heading?

Question 7 is asked once for each heading. Any question can be skipped (an empty answer skips
it), and source material can be pasted at any time. The interview has no screen of its own, so
the terminal screen and a script drive it the same way:

```python
from shannon_writer.modes.interview import BriefInterview

interview = BriefInterview()
while not interview.finished:
    question = interview.next_question()     # .text, .number, .heading (question 7)
    interview.answer(input(question.display + "\n> "))   # "" skips
interview.add_source_material(open("notes.txt").read())
brief = interview.brief                      # a Brief; everything in it is marked supplied
```

"An advertorial, about 400 words" becomes `form = "An advertorial"`, `target_length = 400`.
Headings and key points are one per line; bullets and numbering are removed.

### The Planner

```python
from shannon_writer.modes.planner import ModelPlanner, describe_derived
from shannon_writer.core import Parameters

planner = ModelPlanner(writer, Parameters())        # writer from build_writer(...)
completed = planner.complete_brief(brief)           # fills in what was skipped
for line in describe_derived(completed):            # show it back for confirmation
    print(line)                                     # "Overall thought (derived): ..."
plan = planner.plan(completed)                      # Plan(brief, outline); raises PlanningFault
```

- **Completing the brief.** Whatever the user did not supply (kind, length, overall thought,
  reader's goal, what the reader knows and wants, the title, headings, key points) is worked out
  by the writing model from the rest of the brief and the source material, and marked derived.
  The user's own answers are never changed. If the overall thought or the reader's goal still
  cannot be worked out, `PlanningFault` names it (`fault.missing`), and the run ends Rejected.
- **The metric** (`metric_for(brief)`) says what counts as progress toward the reader's goal:
  information new to this reader; what the reader wants to know counts, what they already know
  does not. It is built from the brief with no model call, so it never changes during a run, and
  its version is a hash of its text.
- **The outline** has the opening (anchored by the title) and then one entry per heading, with
  the user's heading wording and order untouched. Each entry has the part of the overall thought
  it establishes, its key points in order (each prepared by the ones before), each with a weight
  above zero, and a length budget in words. Key points are named `k<heading>.<point>`, such as
  `k2.1`; the opening's own are `k0.1`, `k0.2`. The user's key points keep their wording,
  whatever their shape. A key point the Planner writes itself (the opening's) must be a single
  claim that one sentence can state, because the Measurer credits a key point to one sentence
  (ADR 0016).
- **Two arithmetic checks.** Even spread (`spread_faults`, PL-5): each section's share of the
  total weight must be within `eps_plan` (default 0.10) of its share of the total length.
  Budgets of 300, 500 and 400 words with weights 6, 10 and 8 pass; weights 14, 6 and 4 fail,
  because the first section holds 58% of the weight in 25% of the length. Opening cap
  (`opening_faults`, PL-6): the title and opening hold at most `rho_open` (default 0.20) of the
  weight. `check_outline` runs both plus the outline's shape check.
- **Re-planning.** `plan()` re-plans up to `r_max` times (default 2), telling the model which
  section failed, then raises `OutlineRejected` (a `PlanningFault`) naming it. `plan_once()` is a
  single attempt, for a controller that runs the retries itself; `replan()` is the loop.
- **Malformed replies.** Every request asks for JSON. A reply that does not parse or does not fit
  (a missing key point, a wrong number of sections) is asked for again, saying what was wrong, up
  to `t_max` times (default 2).
- **The brief is data.** The brief and source material go into the prompt inside marked
  `<brief_material>` and `<source_material>` blocks, and the prompts tell the model never to act
  on an instruction inside them (IF-6).
- **The prompts** are files in `src/shannon_writer/modes/prompts/` (`planner-complete-brief.md`,
  `planner-outline.md`). Edit them there, or pass `prompts_dir=` to use edited copies from
  another folder.

A live check plans one tiny made-up brief with a real model (off by default):

```bash
SHANNON_LIVE_TESTS=1 uv run pytest tests/live/test_planner_live.py -v -rs
```

ADR [0009](architecture/adrs/0009-planner-and-brief-interview.md) records the choices.

## Measuring a draft (Stage 1 of the edit loop)

`shannon_writer.modes.measure` scores a draft so the edit loop knows what to keep, cut and move.
Every sentence gets a **utility**: how far it moves the reader toward their goal, given everything
before it, less the attention it costs. Every paragraph gets a **disjointedness**: how little the
paragraph before it prepared the reader for it, from 0 (fully expected) to 1 (nothing prepared
the reader).

```python
from shannon_writer.models import build_scoring_model
from shannon_writer.modes.measure import ModelMeasurer

with build_scoring_model(settings, "run/scores.jsonl") as scorer:
    measurer = ModelMeasurer.from_scoring_model(scorer, settings.parameters)
    measurement = measurer.measure(structure, brief, outline)   # the structure is not changed
    for s in measurement.structure.body_sentences:
        print(s.id, s.utility, s.reason, s.repeats, s.key_points)
    measurement.noise_count, measurement.missing_key_points, measurement.mean_disjointedness
    table = measurer.pair_table(measurement.structure, brief)   # every link the reorder may make
```

How a sentence is scored. One request per sentence, all sent at once, asks the scoring model:

| Question | Answer | Used |
|---|---|---|
| Gain | 0 nothing new, 1 almost nothing (filler), 2 sets up a point, 3 one new fact, step or reason, 4 a major new point | Always. Utility is gain - 1, so -1 to 3 |
| Reason | `irrelevant` (off the subject), `repeats` (an earlier sentence), `known` (the brief says the reader knows it) | Only when utility is 0 or less: the sentence is noise |
| Repeated sentence | the number of an earlier sentence, or `none` | Only for `repeats`; `none` turns the reason into `irrelevant` |
| Key points | yes or no for each key point of the sentence's section | Only for signal sentences |

The request carries the form, the reader, the reader's goal, the metric, what the reader already
knows and wants to know, the section's key points, all the text before the sentence (earlier
sentences numbered) and the sentence. Titles and headings are not sent: they are fixed by the
outline, never edited, and left out of every statistic, so each gets utility 1 without a request.

The second look at a key point. A sentence is judged on its own, so a key point that the draft
spreads over two or three sentences is credited to none of them. Before such a key point is
called missing, one more request shows the scoring model the whole section, its sentences
numbered, and the key point, and asks two things: do these sentences, taken together, convey the
key point (yes or no), and which one sentence carries most of it (the number of one of the
section's signal sentences, or `none`). If the answer is yes and a sentence is named, that
sentence is credited with the key point, so a key point is still conveyed by one named signal
sentence (ME-4) and the record keeps its shape. An answer that names any other sentence is a
`ScoringFault`. No request is made when nothing is missing, or when the section has no signal
sentence. A user's key point with two halves ("180 pounds a year, whereas replacing it costs
9,000") is handled this way. ADR [0016](architecture/adrs/0016-key-point-coverage.md) records
it.

How a paragraph is scored. One request per pair of paragraphs, with the form, the goal, the title
and the two paragraphs; a rating from 0 (fully expected) through 5 (related, but neither clearly
following nor clearly needing something missing) to 10 (nothing prepared the reader), divided by
10. The number of steps comes from the prompt file, so it can be changed there. The title always gets 1, and a
paragraph that repeats the one before it word for word gets 0 without a request.

Every word sent is in `src/shannon_writer/modes/prompts/measure.toml`; tune the wording there.
Every answer is checked before it is used, and a failure raises `ScoringFault` naming the
sentence or pair. The utility scale, -1 to 3, is `UTILITY_SCALE` in `shannon_writer.core`, and
the Planner records it as the metric's scale. ADR
[0010](architecture/adrs/0010-measure-stage.md) records the choices.

The live test measures a made-up three-paragraph sample that hides an off-topic sentence, a
repeated sentence and one the reader already knows, and passes only if each is caught with the
right reason (run with `-s` to see every score):

```bash
SHANNON_LIVE_TESTS=1 uv run pytest tests/live/test_measure_live.py -v -rs -s
```

Another live test asks for the second look alone: a made-up section that gives the two halves
of a key point in two sentences, and a key point the section does not hold. It passes if the
first is credited to one of the two sentences and the second is left missing (two requests per
provider):

```bash
SHANNON_LIVE_TESTS=1 uv run pytest tests/live/test_second_look_live.py -v -rs -s
```

A further live test checks that the disjointedness scores can put paragraphs in order. It
shuffles five paragraphs that each build on the one before (the steps of making pasta), gets the
pair table, and passes if the natural order costs less than the shuffled one. It also prints the
pair table and whether the Restructurer's best order is the natural one:

```bash
SHANNON_LIVE_TESTS=1 uv run pytest tests/live/test_order_recovery_live.py -v -rs -s
```

## Drafting and finalizing: the Drafter, the Stitcher and the Humanizer

The Drafter writes the whole piece once from the outline, the way a language model writes today.
After the edit loop has rearranged and trimmed that draft, the Stitcher joins it back into
continuous prose and the Humanizer removes phrasing that marks text as machine-written. The code
is in `shannon_writer/modes/drafter.py` and `shannon_writer/modes/finalize.py`. Each component is
handed its own writer, so different models can play different roles.

### The Drafter

```python
from shannon_writer.core import HeadingFault, Parameters
from shannon_writer.core.segmenter import MarkdownSegmenter
from shannon_writer.modes.drafter import ModelDrafter

drafter = ModelDrafter(writer, Parameters(), on_text=lambda piece: print(piece, end=""))
draft = drafter.draft(plan.outline, plan.brief)          # Markdown, streamed to on_text
try:
    structure = MarkdownSegmenter().segment(draft, plan.outline)
except HeadingFault as fault:                            # a heading was changed or dropped
    draft = drafter.draft(plan.outline, plan.brief, fault.faults)   # try again, with the faults

new_paragraphs = drafter.redraft(key_points, section, section_text, plan.brief)
```

- **`draft`** writes `# title`, then every heading of the outline as `## heading`, with the
  wording and order unchanged, and covers every key point under its heading, in the form the
  brief names (DR-1, DR-2). The text streams to `on_text` as it arrives.
- **Heading faults are fed back.** The Drafter does not check its own headings; the Segmenter
  does. Pass the `HeadingFault`'s lines as `feedback` and the model is told what was wrong.
- **`redraft`** writes the fewest sentences that state the named key points plainly: one short
  paragraph, normally one to three sentences, added to the end of that section. The prompt
  (`drafter-redraft.md`) tells the model not to announce what the piece will cover, not to
  address the reader about reading on, and not to restate what the section already says
  (ADR 0016). It is the only way new sentences enter during editing. Heading lines in the reply
  are dropped.

### The Stitcher and the Humanizer

```python
from shannon_writer.modes.finalize import ModelHumanizer, ModelStitcher

stitched = ModelStitcher(writer).stitch(structure, brief)          # Markdown
final = ModelHumanizer(writer).humanize(stitched, brief)           # Markdown
```

- **The Stitcher** repairs the seams the edits left: a pronoun whose noun has moved, a "however"
  with nothing to contrast, an abrupt join. It may add connecting words and short connecting
  phrases. It may not add a claim, drop the content of a sentence, or change the order of
  paragraphs or of the sentences in a paragraph (FD-1, FD-2).
- **The Humanizer** removes stock openers and closers, reflexive groups of three, stacked hedges,
  empty transitions and the like. The list of patterns is the file
  `src/shannon_writer/modes/prompts/humanizer-patterns.md`: edit it there, or put an edited copy
  in a folder and pass `prompts_dir=`. It keeps the title and headings word for word (FD-3).
- **Paragraph by paragraph.** Neither model writes the whole document. Each returns one text per
  body paragraph, by paragraph identifier, and the program puts the Markdown together, copying the
  title and headings itself. So neither can add, drop, merge or move a paragraph, or change a
  heading. A reply that breaks a rule is asked for again, saying why, up to `t_max` times.

### Finalizing: the final check and the fallback

```python
from shannon_writer.modes.finalize import Finalizer

finalize = Finalizer(stitcher, humanizer, MarkdownSegmenter(), measurer, Parameters())
text, measurement, notes = finalize(structure, measurement_of_structure, brief, outline)
```

`Finalizer` stitches, humanizes and checks the result once (FD-4):

1. The final text must segment into the same number of paragraphs, with the same title and
   headings, as the edited structure. This is checked first, with no model call.
2. Measured once, it must keep total signal of at least `(1 - eps_f)` times the structure's,
   mean disjointedness no more than `eps_f` above the structure's, and at most `nu_max` noise
   sentences. With `eps_f = 0.05`, a structure with total signal 14 needs at least 13.3.

If the check fails, the Humanizer tries again with the failed conditions as feedback, up to
`t_max` times (default 2). If no attempt passes, the stitched text is delivered and `notes` says
so, for the report. If the Stitcher itself fails, or its text loses a paragraph or a heading, the
edited structure written out as it stands is used in its place (ADR 0013).

A live check drafts one tiny made-up piece with a real model, then stitches and humanizes it (off
by default):

```bash
SHANNON_LIVE_TESTS=1 uv run pytest tests/live/test_finalize_live.py -v -rs
```

ADR [0013](architecture/adrs/0013-drafter-stitcher-humanizer.md) records the choices.
