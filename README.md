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

**Under construction.** The Python program that implements the specification is being built in `src/shannon_writer/`, and you start it by typing `shannon`. So far the command surface and the interactive screen exist: `shannon --help` lists the commands (none for the interactive harness, `setup`, `doctor`, `config`, `run`, `check`), `shannon --version` prints the version, `shannon` alone opens the harness (see below), and every other command prints "Not built yet." and exits with code 2. See [`architecture/Architecture.md`](architecture/Architecture.md) for where each component of the specification will live, and [`AGENTS.md`](AGENTS.md) for the rules of the repo.

Install it for development (needs [uv](https://docs.astral.sh/uv/) and Python 3.11 or newer):

```bash
git clone https://github.com/ijidak/shannon-writer.git
cd shannon-writer
uv sync                 # creates .venv and installs the program and its dev tools
uv run shannon --help
uv run shannon --version
```

### Using the harness

Type `shannon` in the folder that holds (or will hold) your piece. That folder is the writing project. You get a banner, a prompt and a status line at the bottom showing the project, the writing models, the scoring model and the state of the run (`Ready` before anything starts, then the specification's Planning, Drafting, Measuring, Reshuffling, Finalizing, Delivered or Rejected). The model names read "not set" until the settings supply them.

Type what you want written in plain words (planning isn't built yet, so for now it says so), or a slash command. Tab completes commands, the up arrow recalls earlier input, and pasting several lines sends them as one input.

| Command | What it does |
|---|---|
| `/help` | List the commands |
| `/new` | Start a new piece in this project |
| `/brief` | Show or edit the brief (brief.toml) |
| `/plan` | Build the outline from the brief |
| `/draft` | Write the initial draft from the outline |
| `/edit` | Measure and reshuffle the draft until it is stable |
| `/final` | Stitch and humanize the edited work into final.md |
| `/run` | Plan, draft, edit and finalize in one go |
| `/status` | Show the project, the models and the state of the run |
| `/report` | Show the report of the last run (report.md) |
| `/config` | Show the settings and where each one came from |
| `/model` | Show or change the writing and scoring models |
| `/clear` | Clear the screen |
| `/quit` | Leave the harness |

Working now: `/help`, `/status`, `/clear` and `/quit`. The others answer "Not built yet."

Ctrl-C clears a half-typed line or cancels a command that is running. Ctrl-C twice on an empty prompt, Ctrl-D or `/quit` exits. If `shannon` is not running in a terminal (its input or output is piped), it prints `--help` and exits.

Files in the project folder: `brief.toml`, `final.md` and `report.md` are yours to read and edit. Everything else the program writes goes under `.shannon/`: the input history (`.shannon/history`) and one folder per run, `.shannon/runs/<date>_<time>/`. Nothing is written until you type something.

Run the tests and the linter:

```bash
uv run pytest
uv run ruff check
```

The tests never call a real model or the network.
