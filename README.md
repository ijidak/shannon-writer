# Shannon-Writer

> Note: This repo is still an untested work in progress. However, I'm sharing now for those who want to follow along with the development.

# The Human Written Introduction

This section is written entirely by a combination of manual typing and editing as well as voice dictation to Wispr Flow.

## My Goal

This is my latest attempt at creating a better AI ghostwriter. It builds on ideas from earlier attempts.

**This particular incarnation attempts to improve AI writing quality using concepts from information theory.** Thus the name, "Shannon Writer".

## My Theory Regarding Why LLM Writing Is Bad

Reader perception of quality in writing occurs because writing induces **an 'ideal' sequence of state transitions in the reader's mind** as they read a sequence of text from a start to a finish.

However, AI is trained on *all* human content. And, for various reasons, the majority of human content is not "good" -- i.e. it does not induce this ideal sequence of state transitions for the reader.

The reason is that, most humans themselves do not understand how to produce this ideal sequence of state transitions in the reader's mind. And, also that **most human writing is paid and low-budget -- e.g. "human slop."**

In addition, the goal of LLM training to date has focused broadly on measurable/verifiable intelligence -- math, code, translation, etc. But, **writing quality is hard to measure (that's why I define a quality measure as a part of this project).**

Thus, while LLMs excel at some of the hardest mental activities. They have not learned how to consistently induce the ideal sequence of state transitions in the mind of the reader to maximize what I for now call, "pleasantness" -- a quality measure.

Until labs train models specifically to optimize "pleasantness" in writing, LLMs will require low-level guidance.

(See my AI-assisted paper: ["An Information-Theoretic Theory of Pleasantness in Art"](theory/information-theoretic-pleasantness.pdf) (My original prompt to generate the nucleas of the idea is here: ["Measuring Pleasantness via Information-Theory - Chat Session with Astra"](https://docs.google.com/document/d/1ITVN0sno3rQ6EcY6PhhzjUf-G__znLoq0dQXFGXdxqs/edit?usp=sharing))

(Note: **I feel there is likely a better name than pleasantness.** In certain contexts I instead target Utility maximization. It may be that each piece of content maximizes different context-appropriate metrics.)

## The Proposed Design

In this iteration of my AI ghostwriter, **I theorize that the best way to help an LLM induce the ideal sequence of state transitions in the reader's mind is to control the LLM's output itself via state machine** -- more specifically: **a writing harness that implements a collection of state machines designed to control and shape an LLM's output at the sentence and paragraph level.**

To accomplish this, I do the following:

1. **I borrow ideas from Information Theory to define a "pleasantness metric."** For now the metric is conceptual. But, my belief is that it may be possible with sufficient research and rigor to define a mathematical definition of pleasantness tied to Entropy's role in information theory. (See my AI-assisted paper: ["An Information-Theoretic Theory of Pleasantness in Art"](theory/information-theoretic-pleasantness.pdf) (My original prompt to generate the nucleas of the idea is here: ["Measuring Pleasantness via Information-Theory - Chat Session with Astra"](https://docs.google.com/document/d/1ITVN0sno3rQ6EcY6PhhzjUf-G__znLoq0dQXFGXdxqs/edit?usp=sharing))
2. I design a harness that views all writing as a sequence of sentences and across each sentence 's' we attempt to force the LLM to maintain a pleasantness measure 'p' that is always positive. But, the value of p for sentence s is conditioned on all sentences that came prior and especially on the contents of the prior sentence.

**The big idea is that readers stop reading when p (or u in the case of Utility) drops below a threshold 'c' that is the cost of reading the current sentence.** There may be some excess utility based on prior sentences that will cause the reader to proceed a bit further, but generally the user stops reading once the incremental pleasantness / utility dips below the incremental cost to keep reading.

**The goal then is to create a harness that controls an LLM at the sentence and paragraph level to produce a work of writing for which the integral of 'p' across all S is monotonically increasing.**

# AI Documentation Starts Below

## What Is In This Repo

- [`theory/`](theory/README.md): the paper version of the pleasantness theory, ["An Information-Theoretic Theory of Pleasantness in Art"](theory/information-theoretic-pleasantness.pdf), with its LaTeX source and a script that recomputes its numbers.
- [`theory/persuasive-writing/`](theory/persuasive-writing/README.md): a second theory paper, ["An Adversarial Workflow for Persuasive Writing"](theory/persuasive-writing/adversarial-persuasive-writing.pdf). It is the theory behind the persuasive writing type (see [Persuasive writing](#persuasive-writing)): a simulated reader's first question after each paragraph decides what is written next.
- [`system-design/persuasive-writing/`](system-design/persuasive-writing/README.md): the design specification for that flow, ["The Persuasive Writing Flow: An Adversarial Workflow for the Shannon Ghostwriter"](system-design/persuasive-writing/persuasive-writing-flow-design-spec.pdf). It also specifies projects (a corpus of truths, benefits and reader personas prepared in advance, so that a run needs nobody present) and writing types (the user picks a type, and the type picks the flow). The `persuasive` type follows it.
- [`system-design/`](system-design/README.md): the design of the Shannon Ghostwriter as an implementation-independent specification, ["A Harness for LLM-Based Writing"](system-design/shannon-ghostwriter-design-spec.pdf). It applies the theory to a writing harness with a planning mode, an initial draft mode and an editing loop, followed by a final draft.

## What the program does

Shannon Writer is a command-line program that writes a piece of prose, such as an article, an advertorial or a white paper, from a short description you give it. It asks you a few questions about the reader and the points to make, plans an outline for your approval, drafts it with a language model, and then has a second, smaller model score every sentence and paragraph so that the program can cut what does not help the reader and put the rest in a better order. It hands you the finished text (`final.md`) and a plain-language report (`report.md`), and it keeps a record of the run that `shannon check` can verify against the specification.

That is the default way of writing, the `outlined` type. The `persuasive` type writes an article from a project of truths and reader personas that you prepare in advance, and tests it paragraph by paragraph against a simulated reader: see [Projects](#projects) and [Persuasive writing](#persuasive-writing).

You need Python 3.11 or newer (the installer below can fetch it), a terminal, an internet connection and an API key of your own for a model provider. The program is developed on macOS and its automated tests run on Linux. It has not been tried on Windows.

**Contents:** [Install](#install) · [First run](#first-run) · [Quick start](#quick-start) · [Using the harness](#using-the-harness) · [Writing without the screen](#writing-without-the-screen-shannon-run) · [Projects](#projects) · [Persuasive writing](#persuasive-writing) · [Settings](#settings) · [Providers](#providers) · [The scoring model](#the-scoring-model) · [Review by a second writer](#review-by-a-second-writer) · [What to expect](#what-to-expect) · [What leaves your machine](#what-leaves-your-machine) · [Troubleshooting](#troubleshooting) · [Upgrade and uninstall](#upgrade-and-uninstall) · [More documentation](#more-documentation) · [License](#license)

## Install

Pick one. Each puts the `shannon` command on your machine in its own isolated environment, so nothing else on your system changes.

**With [uv](https://docs.astral.sh/uv/) (recommended).** uv also fetches Python 3.11 or newer for the program if you do not have it.

```bash
uv tool install git+https://github.com/ijidak/shannon-writer
```

**With [pipx](https://pipx.pypa.io/).** pipx uses a Python 3.11 or newer that is already on your machine. If your default Python is older, name a newer one with `--python`, for example `pipx install --python python3.12 ...`.

```bash
pipx install git+https://github.com/ijidak/shannon-writer
```

**With neither.** `install.sh` in this repo checks that Python 3.11 or newer is present, uses uv if you have it, otherwise pipx, and otherwise tells you how to get one of them. It runs one install command and nothing else: it never installs uv or pipx for you, never asks for a key, never uses `sudo`, and never downloads another script. Download it, read it, then run it:

```bash
curl -fsSLO https://raw.githubusercontent.com/ijidak/shannon-writer/main/install.sh
less install.sh          # it is short; read it first
sh install.sh            # or: sh install.sh --help
```

When it ends it prints "Installed. Run `shannon setup` next." If you have cloned the repo, `sh install.sh` is already there.

Then check it:

```bash
shannon --version
shannon --help
```

If your shell says `shannon: command not found`, the folder that holds the program is not on your PATH yet. Run `uv tool update-shell` (uv) or `pipx ensurepath` (pipx), then open a new terminal window.

To work on the program itself, see [`docs/development.md`](docs/development.md).

## First run

You need an API key of your own. The simplest is one [OpenRouter](https://openrouter.ai) key, which reaches Claude models, Gemini models and open models hosted by Cerebras through one account. You can use an Anthropic, Google (Gemini) or Cerebras key directly instead (see [Providers](#providers)).

```bash
shannon setup      # the guided questions
shannon doctor     # one tiny request to each configured model, to check that it answers
```

Typing `shannon` with nothing set up yet runs `shannon setup` first. `shannon setup` asks, one question at a time:

1. **The route:** "Use OpenRouter (recommended)" or "Use my own provider keys" (then which of Anthropic, Google or Cerebras).
2. **The key.** A key already in the usual environment variable (such as `OPENROUTER_API_KEY`) or in `credentials.toml` is offered first. Otherwise paste the key (it is not shown as you type), or type the name of an environment variable that holds it. One tiny request checks it.
3. **The primary writing model,** which does the planning, drafting, stitching and humanizing. On OpenRouter you can type part of a name to filter the list, or press Enter for the default.
4. **An optional second writing model** from a different provider, so that one model can review the other. You can say no; review is off by default.
5. **The scoring model,** which makes the many small judgements of the edit loop. Accept the default, name another, or choose a different provider.

Each chosen model gets one tiny test request. A refused key, an empty account or an unknown model stops you there. A provider that is only busy or unreachable earns a warning, and your choice is kept so you can run `shannon doctor` later. Press Ctrl-C at any question and setup writes nothing.

Setup writes two files in your settings folder, which `shannon config path` prints:

| File | Holds |
|---|---|
| `config.toml` | The choices you made: providers and models. Never a key |
| `credentials.toml` | Any key you pasted, readable by you only. A key you named by environment variable stays in that variable and is not copied |

On macOS and Linux the folder is `~/.config/shannon/` (or `$XDG_CONFIG_HOME/shannon/` if that is set); set `SHANNON_CONFIG_DIR` to use another folder. `shannon doctor` prints one line per configured model, never prints a key, and exits with code 1 if any model failed:

```text
Slot              Provider    Model                        Key                                               Request  Time
primary writer    openrouter  anthropic/claude-sonnet-5.5  found in environment variable OPENROUTER_API_KEY  ok       0.84 s
scoring model     openrouter  anthropic/claude-haiku-5.5   found in environment variable OPENROUTER_API_KEY  ok       0.52 s
```

`shannon doctor` also says which model would play the Writer and which the simulated Reader of the persuasive writing type, and warns if they are the same one.

`shannon doctor --offline` only checks that each key is found and sends nothing. Every setup question also has a flag, so setup can be scripted (`shannon setup --yes` takes the defaults). The flags, the failure messages and the exact order of the questions are in [`docs/setup-and-doctor.md`](docs/setup-and-doctor.md).

Your next step is to describe a piece: type `shannon` in an empty folder and you reach the harness prompt, `>`.

## Quick start

One session, from nothing to a finished piece. It takes a few minutes and sends around a hundred requests to your models for a 300-word piece (see [What to expect](#what-to-expect)), so the first time, watch your provider's usage page.

**1. Make a folder for the piece and start the harness in it.** The folder is the writing project: the brief, the final text and the report are written there.

```bash
mkdir basil-article && cd basil-article
shannon
```

**2. Describe what you want.** Type it in plain words. The planner then asks seven short questions, one at a time. Answer, or press Enter to skip one and let the planner work its answer out. Question 7 (the key points) is asked once for each heading you gave. At the end you can paste notes or facts for the piece to draw on.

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

**3. Check what the planner worked out, then approve the outline.** Answers you skipped are shown, marked derived. Then comes the outline as a table: each section's heading, its key points with their weights, its length budget, and its share of the length and of the planned utility. Nothing is drafted until you answer yes. `edit` opens `brief.toml` in your editor (`$EDITOR`) and plans again from what you saved; `re-plan` asks for a different outline from the same brief.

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

**4. Watch it write.** The draft appears as it is written. Then the edit loop measures every sentence and reshuffles: one line per pass, with the pass number, the mean disjointedness, the signal smoothness, the number of noise sentences and what was moved, removed, split and merged. After the loop, a small chart shows the signal of each paragraph before and after. (Example output, shortened. Your wording and numbers will differ.)

```text
# Keeping basil alive

Basil dies in most kitchens within a month. Two habits keep it alive all summer.
...
Pass 1: mean disjointedness 0.39, signal smoothness 0.31, 1 noise sentence(s); moved 0, removed 1, split 0, merged 0
Pass 2: mean disjointedness 0.39, signal smoothness 0.31, 0 noise sentence(s); no reshuffle
Signal per paragraph:
...
```

**5. Read the result.** The final text is in `final.md` and the report in `report.md`, both in the project folder. The last lines name the outcome and say what it means:

```text
Saved the final text to /home/you/basil-article/final.md (287 words) and the report to /home/you/basil-article/report.md.
Converged: the edit loop reached stability, so another pass would not have changed the work.
```

| Outcome | What it means |
|---|---|
| Converged | The edit loop reached stability, so another pass would not have changed the work |
| Bounded | The edit loop stopped at its limit before the work was stable, and the best version it had was delivered |
| Partial | A fault got in the way: the run stopped early or left a key point out, and the text delivered is built from the last version that was measured |
| Rejected | No text was produced |

Converged, Bounded and Partial all deliver a text. Bounded and Partial are normal results, not crashes: `report.md` says which one the run ended as, why, and what to look at. Read it before you use the text.

`report.md` is written for a person: the outcome, the final scores, the paragraphs outside the preferred bands, what each pass did, the chart, and how many requests and tokens each model used. Inside the harness `/report` prints it, `/status` shows where the piece is, and `/new` starts another piece (the old brief is kept under `.shannon/briefs/`).

## Using the harness

Type `shannon` in the folder that holds (or will hold) your piece. You get a banner, a prompt and a status line at the bottom showing the project, the writing models, the scoring model and the state of the run. Type what you want written in plain words, or a slash command. Plain text starts the planner's interview for a new piece; if the folder already has a `brief.toml`, use `/run` instead. Tab completes commands, the up arrow recalls earlier input, and pasting several lines sends them as one input. When the harness has asked you something, the prompt changes from `>` to `?` and your next line is the answer.

| Command | What it does |
|---|---|
| `/help` | List the commands |
| `/new` | Start a new piece in this project. The brief of the piece before moves to `.shannon/briefs/` |
| `/brief` | Show the brief (`brief.toml`) and where each answer came from. `/brief edit` opens it in your editor |
| `/plan` | Build the outline from the brief, show it, and ask for approval |
| `/draft` | Write the initial draft from the approved outline, shown as it is written |
| `/edit` | Measure and reshuffle the draft until it is stable: one line per pass, then the chart |
| `/final` | Stitch and humanize the edited work into `final.md`, and write `report.md` |
| `/run` | Do everything that is left: plan, draft, edit and finalize, stopping only for the outline's approval. With the persuasive type it runs that instead (see [Persuasive writing](#persuasive-writing)) |
| `/type` | Show the writing type of the next run. `/type NAME` chooses one for this session |
| `/status` | Show the project, the models, the writing type, the state of the run and where the piece is |
| `/report` | Show the report of the last run (`report.md`) |
| `/project` | Show the project's truths, benefits and personas (see [Projects](#projects)) |
| `/config` | Show the settings and where each one came from |
| `/model` | Show or change the writing and scoring models |
| `/clear` | Clear the screen |
| `/quit` | Leave the harness |

`/plan`, `/draft`, `/edit` and `/final` run one step each, in that order, so you can stop and look after each. Ctrl-C clears a half-typed line. While a run is working, Ctrl-C stops it between steps: the run's record is kept, the text as it stood is delivered if anything had been measured (the outcome is then Partial), and `/run` can write the piece again. Ctrl-C twice on an empty prompt, Ctrl-D or `/quit` exits. If `shannon` is not running in a terminal (its input or output is piped), it prints `--help` and exits.

The folder holds `brief.toml`, `final.md` and `report.md`, which are yours to read and edit. Everything else the program writes goes under `.shannon/`: the input history, briefs that `/new` set aside, one folder per run in `.shannon/runs/`, and an optional project settings file. The run folders hold your text (in JSON), so if the project is in a git repository, add `.shannon/` to its `.gitignore`. More detail, including what each file in a run folder holds, is in [`docs/harness.md`](docs/harness.md).

## Writing without the screen: `shannon run`

`shannon run` writes a piece from a `brief.toml` and prints its progress as plain lines, so it works in a script or with its output sent to a file. It does what `/run` does.

```bash
shannon run                                  # brief.toml in the current folder
shannon run --brief notes/brief.toml --yes   # another brief; approve the outline without asking
shannon run --project ~/pieces/basil --yes   # another project folder
shannon run --review --yes                   # have the second writer review this run
shannon run --type outlined                  # choose the writing type (see below)
shannon run --help
```

A brief is a small TOML file. Anything you leave out, the planner works out and writes back, marked derived:

```toml
form = "how-to article"
target_length = 300                  # words
overall_thought = "Basil lives all summer with enough sun and careful watering."
reader = "People who keep killing supermarket basil."

[[headings]]
text = "Light"
key_points = ["Six hours of sun", "Turn the pot"]

[[headings]]
text = "Water"
key_points = ["Water when dry", "Empty the saucer"]
```

Every key is explained in [`docs/brief.md`](docs/brief.md). Without `--yes`, `shannon run` shows the outline and reads the answer to "Approve this outline?" from standard input; if there is no answer, nothing is drafted. The exit code is 0 for Converged or Bounded, 1 for Partial, and 2 for Rejected or when no run was made (no brief, settings that do not load, a missing key, or an outline that was not approved).

Every run has a **writing type**, which decides how the draft is written. `outlined`, the default, is everything this README describes: a brief, an outline you approve, one draft, then the edit loop and the final draft. `shannon types` lists the types, what each does and what it needs. A run takes its type from `shannon run --type NAME` (or `/type NAME` in the harness), else from a line `type = "NAME"` in a `project.toml` at the top of the project folder, else `outlined`. A name that is not a type is an error that lists the types.

To check that a finished run did what the specification says, type `shannon check` in the project folder. It makes no model calls and costs nothing; see [`docs/checking-a-run.md`](docs/checking-a-run.md). For a persuasive run it also checks the drafting flow against the persuasive specification's Table 12, from the run's `record.jsonl`.

## Projects

The persuasive writing type (next section) writes from a **project**: a corpus you prepare once, so that a run can finish with nobody present. A project holds **truths** (statements you vouch for, the only claims an article may make), **benefits** a reader might want, and **personas**, each with a **soul document** that describes one kind of reader. It is the project folder you already have, with a few files at the top: `project.toml`, `truths.md`, `benefits.md` and `personas/<id>.md`.

Make one, then check it. Neither command calls a model:

```bash
mkdir cast-iron && cd cast-iron
shannon project init     # write starter files, each with one commented example
                         # now edit them: at least 3 truths, 1 benefit, 1 persona
shannon project check    # one line per problem; exit 0 if complete, 2 if not
shannon project show     # the name, version, counts and every item (the same as /project)
```

Each takes `--project DIR` to name another folder. A truth looks like `- T1: The kettle boils a litre in under three minutes.`, with an indented `Source:` line if you have one; a benefit is `- B1: A hot drink without the wait.`; a persona is a file such as `personas/commuter.md` that describes the reader as a person. The format is in [`docs/projects.md`](docs/projects.md), and how to write a good soul document, truth and benefit is in [`docs/persuasive-writing.md`](docs/persuasive-writing.md#preparing-a-project-that-works). A complete, made-up project to look at or copy is [`examples/persuasive-cast-iron`](examples/persuasive-cast-iron/README.md): a seller of cast-iron pans, with 25 truths, 3 benefits and 2 personas. To have an agent build a project from your own notes, give it [`docs/preparing-a-project.md`](docs/preparing-a-project.md): it lists the questions a project answers, the rules for working from notes, the formats, and what the agent should report back.

## Persuasive writing

The `persuasive` writing type writes an article from a project. A Writer model and a simulated Reader model, which plays one of your personas, first agree on a **thesis** and on the truths that prove it. The Writer then writes one paragraph (a **segment**) at a time. After each, the Reader is shown the article so far and says the first question that comes to mind, and the Writer **rules** on it: answer it now, answer it later, set it aside, or record it as a **gap**, a question no truth answers. A conclusion and the Reader's verdict follow, then the same edit loop and final draft as every run, and a second verdict on the final text. The Writer may only claim what your truths say.

**Run it.** From the project folder (or with `--project DIR`):

```bash
cp -r examples/persuasive-cast-iron ~/cast-iron     # to try the example; a run writes into its project folder
shannon project check --project ~/cast-iron          # exit 0: the project is complete
shannon run --type persuasive --project ~/cast-iron  # writes the article; asks nothing
```

A `project.toml` with `type = "persuasive"` (the example has one) makes `--type persuasive` the default for that folder. The run prints one line per step, and it never changes your project's files. It writes:

| File | What it is |
|---|---|
| `final.md` | The article |
| `articles/<run>.md` | A copy of the article that the next run does not replace |
| `report.md` | The report, for a person |
| `.shannon/runs/<run>/record.jsonl` | Every turn of the run, one JSON line each |

**Read the result.** The last lines name the outcome, as for any run, and the exit code follows it: 0 for Converged or Bounded, 1 for Partial, 2 for Rejected. A run is Rejected when the project is incomplete, when no agreement is found (see below), or when it fails before a paragraph is written. `report.md` starts with the outcome and, when they happened, three facts: the pause was reached, gaps were found, or the Reader said no. Then it shows the persona, benefit, promise and thesis, the negotiation, every question with its ruling, the gaps, both verdicts and the truths behind each paragraph. [`docs/persuasive-writing.md`](docs/persuasive-writing.md#reading-the-report) explains each part, and [the walk-through](docs/persuasive-walkthrough.md) shows one run from the project to its report.

**What to do with what you read:**

- **A gap** means the Reader asked something that matters to them and no truth answers it. Add a truth you can vouch for and run again, or accept that the reader is left with the question.
- **No agreement** means the truths could not carry that benefit to that reader. The report shows the Reader's reasons. Add truths, or try `--benefit` or `--persona` with another choice.
- **A Reader verdict of no** on the final text means the article is delivered but not convincing to this reader. It is never called convincing. Read the reasons.

**The pause.** An unattended run (the default for `shannon run`) cannot grow forever: after every 20 accepted questions it wraps up, so the article has at most 20 more body paragraphs than the starting outline had (5 in the specification's worked example, so at most 25). `--attended` asks you on standard input at each pause whether to *continue*, *wrap up* or *stop*. `/type persuasive` and then `/run` in the harness is always attended, shows each step on the screen, and asks at the pause. See [`docs/harness.md`](docs/harness.md#a-persuasive-run-in-the-harness).

**Options.** `--persona ID`, `--benefit ID` and `--truth ID` fix a choice the Writer or a random draw would otherwise make (an identifier that is not in the project is an error, and nothing runs). `--length N` asks for N body paragraphs. `--attended` is above. `--brief` and `--yes` do not apply to this type. The models that play the Writer and the Reader are `roles.persuasive_writer` and `roles.reader`: set up a second writing model so that two different models take part. Every option and setting is in [`docs/persuasive-writing.md`](docs/persuasive-writing.md#options-and-settings) and [`docs/settings.md`](docs/settings.md).

**Check it afterwards.** `shannon record` prints the latest run one turn to a line, without your truths or the article (`--kind ruling` shows only some kinds; `--json` prints everything). `shannon check` makes the persuasive specification's checks on the run from its record, with no model call. See [`docs/harness.md`](docs/harness.md#reading-a-run-shannon-record) and [`docs/checking-a-run.md`](docs/checking-a-run.md#checking-a-persuasive-run).

**What it costs.** A persuasive run makes many more requests to the writing models than an outlined run, before the edit loop's own scoring requests. The specification estimates 31 drafting requests for its worked example, and about 32, 39 or 54 if the Writer accepts 20, 40 or 60 percent of the Reader's questions. These are estimates from a model, not measurements. What drives the number, and the rest, is in [`docs/persuasive-writing.md`](docs/persuasive-writing.md#what-a-run-costs). `--estimate` prints how many requests a run of your project can make, and sends none. For your first real run, see [making your first real run](docs/first-persuasive-run.md).

## Settings

Nothing about a provider, a model or a tuning value is hard-wired. Each is a default that a settings file or an environment variable can change. From lowest to highest precedence:

1. built-in defaults,
2. the user file, `config.toml` in your settings folder (`shannon config path` prints it),
3. the project file, `.shannon/config.toml` in a writing project, and
4. environment variables, one per setting.

You rarely edit a file by hand. `shannon setup` writes the model choices, and `shannon config` reads and changes the rest:

```bash
shannon config path                      # where the settings files are
shannon config show                      # every setting, where each value came from, and which keys were found
shannon config get scorer.model          # one effective value
shannon config set scorer.max_concurrency 4
shannon config set --project writers.primary.provider anthropic    # only for this project
```

The settings you are most likely to want:

| Setting | Environment variable | Meaning |
|---|---|---|
| `writers.primary.provider`, `writers.primary.model` | `SHANNON_WRITER_PRIMARY_PROVIDER`, `SHANNON_WRITER_PRIMARY_MODEL` | The main writing model |
| `writers.secondary.provider`, `writers.secondary.model` | `SHANNON_WRITER_SECONDARY_PROVIDER`, `SHANNON_WRITER_SECONDARY_MODEL` | An optional second writing model, for review |
| `scorer.provider`, `scorer.model` | `SHANNON_SCORER_PROVIDER`, `SHANNON_SCORER_MODEL` | The small model that scores sentences and paragraphs |
| `scorer.max_concurrency` | `SHANNON_SCORER_MAX_CONCURRENCY` | How many scoring requests may be in flight at once (default 8). Lower it if your provider rate limits you |
| `review.enabled` | `SHANNON_REVIEW_ENABLED` | Whether the second writer reviews the first one's work (default false) |
| `parameters.k_max` | `SHANNON_PARAM_K_MAX` | The most reshuffles in the edit loop (default 5) |
| `SHANNON_CONFIG_DIR` | | Use this folder for `config.toml` and `credentials.toml` |

A settings file holds only the name of the environment variable that holds a key, never the key. Keys are looked up in the environment first, then in `credentials.toml` (`chmod 600`; `shannon setup` makes it that way). The full reference, with all 44 settings and their environment variables, the other tuning values of the specification's Table 2, and an example file, is in [`docs/settings.md`](docs/settings.md).

## Providers

| Route | Key variable | Default writing model | Default scoring model | Notes |
|---|---|---|---|---|
| **OpenRouter** (recommended) | `OPENROUTER_API_KEY` | `anthropic/claude-sonnet-5.5` | `anthropic/claude-haiku-5.5` | One key and one bill for Claude, Gemini and open models, including Cerebras-hosted ones. Claude names use a dot (`claude-sonnet-5.5`) here. See the caution below |
| **Anthropic** (direct) | `ANTHROPIC_API_KEY` | `claude-sonnet-5-5` | `claude-haiku-5-5` | Claude names use a dash (`claude-sonnet-5-5`) here |
| **Google** (direct) | `GEMINI_API_KEY` | `gemini-3.8-flash` | `gemini-3.5-flash-lite` | The Gemini API |
| **Cerebras** (direct) | `CEREBRAS_API_KEY` | `gpt-oss-120b` | `gpt-oss-120b` | Very fast; one model serves both jobs |

The writers and the scorer may each use a different provider. Setup offers the defaults above; any other model name the provider accepts will do (`shannon config set writers.primary.model NAME`). Model names change often. If a request fails with "model not found", the name has probably been retired: check the provider's own list and see [Troubleshooting](#troubleshooting). The defaults are kept in `src/shannon_writer/config/defaults.py` and were last checked on 2026-12-06.

Caution about OpenRouter: it is the recommended route because one key reaches everything, but the program's OpenRouter support has so far been tested only against recorded replies in its test suite, not against the live OpenRouter service. If something odd happens, run `shannon doctor`, and try a direct provider key to see whether the route is the cause.

## The scoring model

The edit loop is where this program differs from asking a model to write. After the first draft, a separate model scores every sentence (how much does it move the reader toward their goal, given everything before it?) and every pair of paragraphs (how well does one prepare the reader for the next?). The program then cuts the sentences that add nothing, reorders paragraphs, splits and joins them, and scores again, until the work stops changing or hits its limit.

Three things follow, and you should know them before the first run:

- **Scoring makes many small requests.** One request per sentence, one per pair of paragraphs the reorder might link, and one more look at any key point that seems to be missing, repeated after each reshuffle. Answers it has already received are remembered for the run, so an unchanged sentence is not scored twice. Even so, a 300-word piece took 80 to 95 scoring requests in two test runs (against 4 writing requests), and a longer piece takes more.
- **Some scoring models think before they answer.** A reasoning model may spend many tokens on thinking before it writes a few words of score, and you are billed for those tokens as output. A run therefore costs more in scoring tokens than in writing tokens, and the writing model is not the main expense. `report.md` lists requests and tokens for each model, so check it after your first run.
- **A small, fast model is the right size.** Each judgement is narrow, so speed and price per request decide how long and how much a run costs. Start with the provider's default scoring model. If the report shows many invalid replies, or the scores look arbitrary on a few paragraphs you can judge yourself, move up one size with `shannon config set scorer.model NAME`.

The scoring model needs the same kind of key as the writers and may use a different provider from them. If you set up only one key, the scorer uses it, with that provider's small model.

## Review by a second writer

You can set up two writing models from different providers and have the second challenge the first one's work at the outline, the first draft and (optionally) the final text. It is **off by default**. To turn it on, answer yes to the second-writer question in `shannon setup`, then run `shannon config set review.enabled true`, or use `shannon run --review` for one run. It adds requests and cost. If review is on but no second writer is configured, every run says so and goes on without review. How it works, and what `report.md` then shows, is in [`docs/review.md`](docs/review.md).

## What to expect

- **A run costs real money, and mostly in scoring.** See [The scoring model](#the-scoring-model). Try a short piece (about 300 words) first.
- **Two runs of the same brief can differ.** A language model does not answer identically each time, even when asked for its most predictable answer: some providers ignore that request. Within one run the program remembers its scoring answers so that it stays consistent with itself, but a second run starts afresh. The text, the number of passes and even the outcome can change.
- **Partial and Bounded outcomes are normal.** A run that ends Partial (a fault got in the way, or a key point could not be covered) or Bounded (the loop hit its limit before the work was stable) still delivers a text, and `report.md` says what happened. Rejected means no text was produced: the planner could not work out the overall thought or the reader's goal, the outline or the draft kept failing its checks, or nothing could be measured.
- **A persuasive run makes many more requests than an outlined one.** About 30 to 55 to the writing models for the drafting flow alone (estimates from the specification's model, not measurements: no real run has been made yet), plus the edit loop's scoring requests. See [Persuasive writing](#persuasive-writing).
- **`shannon check` verifies the process, not the prose.** It confirms that the run followed the specification, using only the run's record. It cannot say whether the text is good or kept its meaning.
- **The OpenRouter route has not been tested against the live service,** only against recorded replies (see [Providers](#providers)).
- **Review by a second writer is off by default.**
- **Windows has not been tried.**

## What leaves your machine

- **What is sent.** Your description and answers (the brief), any source material you pasted, and the text of the draft, as it changes, are sent to the model providers **you configured**, and to no one else. The writing models receive the brief, the outline and the draft. The scoring model receives the form of the piece, the reader and goal, the sentences or paragraphs being scored and the text before them. With OpenRouter, requests go to OpenRouter and on to the model's host; they carry the application name "Shannon Writer" in an `X-Title` header. `shannon setup` also asks OpenRouter for its public list of models.
- **In a persuasive run** the same rule holds, with two models. The truths, the benefits, the soul documents and every version of the article are sent to the provider of the Writer model. The provider of the Reader model gets less: the chosen soul document, the promise and the thesis with each request, the truths when it is asked whether they prove the thesis, and the article so far, the draft or the final text when it asks a question or gives a verdict. It never receives the benefits, your other personas or the outline. With one model for both roles, one provider gets all of it. If you use two providers, both see your truths and your article.
- **Where it goes.** Only to the addresses of the four providers: `openrouter.ai`, `api.anthropic.com`, `generativelanguage.googleapis.com` (Google) and `api.cerebras.ai`, whichever you use. Each provider's own terms say what it does with what it receives. The program has no server of its own, sends no analytics or usage data anywhere, and makes no other network connection while it runs. The installers (uv, pipx, `install.sh`) fetch the program from GitHub when you install or upgrade it.
- **Your keys** are stored only in your own `credentials.toml` (readable by you only) or in your own environment variables, and are sent only to the provider they belong to. They are never written to settings files, logs, run records or reports, and `shannon config show` and `shannon doctor` never print them.
- **What stays on disk.** Everything the program writes is in your settings folder and in your project folder: `brief.toml`, `final.md`, `report.md` and `.shannon/`. The run records there hold your text. The scoring model's answer cache holds a hash of each request and its answers, not your text. Logs never contain your text or a key.

## Troubleshooting

Start with these three commands. None prints a key:

```bash
shannon doctor           # does each configured model answer?
shannon config show      # what is configured, where each value came from, which keys were found
shannon --version
```

| What you see | What to do |
|---|---|
| `shannon: command not found` | The install folder is not on your PATH. Run `uv tool update-shell` or `pipx ensurepath`, then open a new terminal window |
| "No settings yet, so setup runs first." | Expected the first time you type `shannon`. Answer the questions, or run `shannon setup` yourself |
| "The primary writer rejected the key. Run `shannon doctor`." (or the scoring model) | The key is wrong, revoked or for another provider. Run `shannon setup` to enter a new one. If you also have the usual variable set in your shell, it wins over `credentials.toml` (see `shannon config show`) |
| "The ... account is out of credit." | Add credit at the provider, or choose another model with `shannon setup` |
| "The provider does not know the ... model" | The name is wrong or retired. OpenRouter wants `anthropic/claude-sonnet-5.5`; Anthropic wants `claude-sonnet-5-5`. Choose another with `shannon setup`, or `shannon config set writers.primary.model NAME` |
| "is rate limiting requests" | Wait a minute and try again, or lower `scorer.max_concurrency` (`shannon config set scorer.max_concurrency 3`) |
| "could not be reached" or "busy or down" | Check your internet connection, then `shannon doctor`. A busy provider usually recovers in minutes |
| `shannon: .../config.toml: setting '...' must be ...` | A setting in the file it names is not valid. Fix it, or change it with `shannon config set` |
| A warning that `credentials.toml` is readable by others | Run the `chmod 600` it prints |
| The run ended Partial or Bounded | Read `report.md`: it says why and what to check. See [What to expect](#what-to-expect). You can run again |
| `shannon run` made no run (exit code 2) | Read the message: usually no `brief.toml`, a missing key, or no answer to "Approve this outline?". Use `--yes` to approve without asking |
| `shannon` prints help and exits | It was not started in a terminal (its input or output is piped). Run it directly in a terminal |
| pipx says your Python is too old | Name a newer Python: `pipx install --python python3.12 git+https://github.com/ijidak/shannon-writer`, or use uv |
| You want to see exactly what a run did | `.shannon/runs/<date>_<time>/` in the project folder holds its record; `shannon check` verifies it |

If it still does not work, open an issue on [the GitHub repo](https://github.com/ijidak/shannon-writer/issues) with the output of `shannon --version` and `shannon doctor`. Do not paste your keys, or private text from `report.md` or the run folder.

## Upgrade and uninstall

**Upgrade** to the newest version from GitHub. [`CHANGELOG.md`](CHANGELOG.md) says what changed:

```bash
uv tool upgrade shannon-writer       # if you installed with uv
pipx upgrade shannon-writer          # if you installed with pipx
shannon --version
```

If it reports nothing to upgrade and you know there is something newer, reinstall from the address instead: `uv tool install --force git+https://github.com/ijidak/shannon-writer` or `pipx install --force git+https://github.com/ijidak/shannon-writer`. Running `install.sh` again does the same. Your settings, keys and projects are not touched.

**Uninstall.** First note where your files are, because the program will not be there to tell you afterwards:

```bash
shannon config path        # prints the settings file, the credentials file and the project file
```

Then remove the program and, if you want everything gone, its files:

```bash
uv tool uninstall shannon-writer     # or: pipx uninstall shannon-writer
rm -r ~/.config/shannon              # the settings folder: config.toml and credentials.toml
```

The settings folder is `~/.config/shannon/` on macOS and Linux (or `$XDG_CONFIG_HOME/shannon/`, or the folder `SHANNON_CONFIG_DIR` names; on other systems, the folder `shannon config path` printed). `credentials.toml` in it holds any key you pasted into setup, so deleting the folder deletes those keys from your machine. A key you kept in an environment variable is in your shell profile instead, and keys can also be revoked at the provider. Each writing project keeps `brief.toml`, `final.md` and `report.md`, which are your work, and a `.shannon/` folder with its run records, history and optional project settings; delete `.shannon/` if you want those gone. Nothing else is written anywhere.

## More documentation

Open [the visual guide](docs/index.html) in a browser from a local checkout. No server or build
is needed. Start with [setup](docs/setup-and-doctor.html) or
[trace a real run](docs/walkthrough.html) and try changing the reorder margin. Each guide
links to its full Markdown reference at the top.

- [`docs/persuasive-writing.md`](docs/persuasive-writing.md): the persuasive type in detail (what the Writer and the Reader do, how to write a soul document, truth and benefit, the rulings, gaps, the pause, cost), with [a walk-through of one run](docs/persuasive-walkthrough.md) and [making your first real run](docs/first-persuasive-run.md).
- [`docs/`](docs/README.md): settings reference, the brief format, the harness and `shannon run` in full, `shannon setup` and `shannon doctor` in full, review by a second writer, checking a run, a walk-through of one real outlined run traced through the code, how each component works, using the code from Python, and developing the program.
- [`architecture/Architecture.md`](architecture/Architecture.md): how the program is built, with a diagram of the components and the flow of a run, and [`architecture/adrs/`](architecture/adrs/), the decision records.
- [`system-design/`](system-design/README.md) and [`theory/`](theory/README.md): the papers.
- [`CHANGELOG.md`](CHANGELOG.md): what changed in each version.
- [`TODO.md`](TODO.md): follow-ups the author has parked, with where to look for each.
- [`AGENTS.md`](AGENTS.md): the rules for coding agents working in this repo.

## License

- **The program** (everything outside the two paper folders, plus the `worked-example.py` scripts inside them) is under the [MIT License](LICENSE), © 2026 Ayo Ijidakinro. You may use, change and redistribute it, as long as the copyright notice and the license text stay with every copy or substantial part of it.
- **The papers** (the `.tex` and `.pdf` files in [`theory/`](theory/README.md) and [`system-design/`](system-design/README.md)) are under [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/) (CC BY 4.0). You may share and adapt them as long as you credit the author, link to the license and say whether you changed anything. Each folder's README gives a suitable credit line.

If you build on this work, please cite it: [`CITATION.cff`](CITATION.cff) has the details, and GitHub shows them under "Cite this repository".
