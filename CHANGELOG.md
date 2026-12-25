# Changelog

All notable changes to Shannon Writer are listed here, newest first. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/). To upgrade, see
[Upgrade and uninstall](README.md#upgrade-and-uninstall) in the README.

## Unreleased

### Added

- An offline [visual guide](docs/index.html) with a searchable index, diagrams, and interactive
  examples for the documentation.
- `docs/preparing-a-project.md`: a page to hand to an agent, with your notes, so that it builds a project. It lists the 19 questions a project answers (the readers, the benefits, the truths, the project), the rules for working from notes (truths come only from the author, an unanswered question is reported and not filled in), the formats, the steps, and the report to give back, with a small example that a test loads with the program.
- `TODO.md`, at the top of the repo: follow-ups the author has parked (testing the persuasive type first, then open questions on the theory paper, the design specification and the program), each with where to look.
- `shannon run --type persuasive --estimate` prints how many requests a run of the project can make, and sends none: the Reader's and the Writer's requests, each as the most an unattended run can make and as an expected figure (the specification's Section 9.3, Proposition 3 and Equations 1 to 4), the models that would play the Writer, the Reader and the scoring model, and a line that the edit loop adds its own. It checks that the project is complete first and exits 2 if not, as a run does. The same estimate is printed when a run starts. `docs/first-persuasive-run.md` is a guide to the first real run, and `tests/live/test_persuasive_live.py` is a live test of a whole run on a tiny made-up project (skipped unless `SHANNON_LIVE_TESTS=1` and a key are set). See ADR 0033.
- A user guide for the persuasive writing type. The README now takes a reader from a project
  (`shannon project init`, `shannon project check`) through an unattended run
  (`shannon run --type persuasive`) to the article, the report and the record, and its "What
  leaves your machine" section covers both models. New pages: `docs/persuasive-writing.md` (what
  the Writer and the Reader do, how to write a soul document, a truth and a benefit, the seven
  rulings, gaps, a failed negotiation, the pause, every option, and what a run costs, as estimates)
  and `docs/persuasive-walkthrough.md` (one run from project to report, from a scripted run that
  follows the specification's worked example: illustrative, not a real model run, and checked by
  `tests/test_docs_persuasive.py`). `architecture/Architecture.md` describes the persuasive flow as
  one section with a diagram. `docs/projects.md` now shows the full output of an incomplete project.
- A persuasive run in the harness is attended. With `/type persuasive` (or a project whose
  `project.toml` says so), `/run` first says what is fixed for the run and what the Writer will
  choose, shows each negotiation round, each of the Reader's questions with the Writer's ruling and
  each segment as it happens, and asks at the pause on the screen: "N reader questions have been
  accepted so far. Continue, wrap up or stop?" (Ctrl-C at the question counts as wrap up). The
  status line shows the stage by the names of the specification's Figure 2. `/brief`, `/plan`,
  `/draft`, `/edit` and `/final` say they belong to the outlined type. `shannon run --attended`
  still asks on standard input.
- `shannon record [RUN] [--project DIR] [--json] [--kind KIND ...]` prints the record of a
  persuasive run, one turn to a line (sequence number, time, kind, who acted and a short summary),
  without the project's text or the article; `--json` prints the raw lines. See `docs/harness.md`.
- `shannon check` checks a persuasive run against the persuasive specification's Table 12: after
  the usual checks of the edit loop (with `plan-spread` skipped, as there is no Planner), one line
  per row, from `record.jsonl` alone: the project and its version, that the Reader was shown only
  what it may see, replay, the draws against the run's seed, the negotiation, the writing loop,
  the rulings, gaps and pause, the verdicts, the hand-over, the report and the record. What a row
  asks that the record cannot show is printed as "not checkable from the record", with the
  reason. `--earlier COPY` compares an earlier copy of the record, entry by entry. Runs of the
  outlined type are checked exactly as before. See `docs/checking-a-run.md` and ADR 0031.

- The persuasive writing type runs. `shannon run --type persuasive --project DIR` (or a project
  whose `project.toml` says `type = "persuasive"`) writes an article from the project with nobody
  present: a Writer and a simulated Reader agree on a thesis, the Writer answers the Reader's
  questions one paragraph at a time, then the usual edit loop and final draft. It writes `final.md`,
  `report.md`, a copy of the article in `articles/<run>.md` and the record of every turn in
  `.shannon/runs/<run>/record.jsonl`, and never changes the project's files. Options:
  `--persona`, `--benefit`, `--truth`, `--length` and `--attended` (ask at the pause; without it
  nothing is asked). The report starts with the pause, the gaps or a *no* from the Reader when
  they happened. See "Persuasive writing" in the README and `docs/harness.md`.
- An example project, `examples/persuasive-cast-iron`: a made-up seller of cast-iron pans with
  25 truths, 3 benefits (one, "cook without any fat", deliberately unsupported) and 2 personas, ready
  for the persuasive flow. `shannon project check --project examples/persuasive-cast-iron` checks it.
- Settings for the persuasive writing type: `persuasive.max_starts`,
  `persuasive.max_rounds`, `persuasive.answers_per_question`, `persuasive.pause_every`,
  `persuasive.max_revisions`, `persuasive.length`, `persuasive.accept_rate` and
  `persuasive.min_truths` (the limits of the specification's Table 3), and `roles.persuasive_writer`
  and `roles.reader` (which model plays the Writer and which plays the simulated Reader). With no
  second writer the primary one plays the Reader, and a note says so. `shannon doctor` now says which
  model plays each of the two roles and warns when it is the same one. Runs of the existing type
  are unchanged. See `docs/settings.md`.
- Projects: the corpus a persuasive run writes from, prepared in advance. A project is the folder
  you already have, with `project.toml`, `truths.md`, `benefits.md` and `personas/<id>.md` at the
  top. `shannon project check` lists what is missing or wrong, one line per problem, and exits 2
  if the project is not complete; `shannon project show` prints what it holds and its version;
  `shannon project init` writes starter files without overwriting any; `/project` shows the same
  in the harness. See `docs/projects.md`. None of these commands calls a model.
- Writing types. Every run has one, which decides how the draft is written; `outlined`, the
  default, is the run the program has always made, unchanged. `shannon types` lists the types,
  `shannon run --type NAME` and `/type NAME` in the harness choose one, and a `type` key in a
  `project.toml` in the project folder sets the folder's default. An outlined run's `run.json`
  now records `"type": "outlined"`; older records read as outlined and still pass `shannon check`.
  `shannon project check --type` takes the same type names.
- A second theory paper, "An Adversarial Workflow for Persuasive Writing", in
  `theory/persuasive-writing/`. It argues that questions from a simulated reader are a better way than an outline of topics to
  guide a language model toward logical, cohesive writing, and is the theory for the persuasive
  writing type.
- A draft design specification, "The Persuasive Writing Flow: An Adversarial Workflow for the
  Shannon Ghostwriter", in `system-design/persuasive-writing/`. It specifies projects (a corpus
  of truths, benefits and reader personas prepared in advance, so that a run can go unattended),
  writing types (the user's choice of type picks the drafting flow) and the persuasive flow as the
  first new type.
  Nothing in the program changes yet.
- Groundwork for the persuasive writing flow in the edit loop. A run can be told to keep the last
  paragraph of its draft (a conclusion) in last place: the edit loop then never moves it, divides
  it or merges it, though it still removes noise sentences from it, and `shannon check` adds a
  check that it stayed last. A draft with no headings is edited as one section under its title.
  Both are reached from Python only for now (`Controller.run(..., fix_last_paragraph=True)`);
  nothing changes for a piece written today, and its record is the same byte for byte (ADR 0023).
- A walk-through of one real run, traced through the code pass by pass, with the numbers each
  step produced: `docs/walkthrough.md`.
- Licenses. The program is under the MIT License (`LICENSE`). The two papers in `theory/` and
  `system-design/` are under Creative Commons Attribution 4.0 (CC BY 4.0), with the full text in
  each folder. `CITATION.cff` says how to cite the work.

### Changed

- `docs/preparing-a-project.md` and `docs/persuasive-writing.md` no longer ask for a reader's wrong
  beliefs. Q2 now asks only what the reader already believes, and Q17 only about doubts. The question
  numbers are unchanged, and so is the program.
- The theory paper "An Adversarial Workflow for Persuasive Writing" now defines its two key words
  as a local and a global property of a sequence of segments (a segment is a stretch of text that
  carries one thought; in the method, one paragraph). Cohesive: each segment connects to the one
  just before it. Logical: each segment answers the question a reader of everything so far would
  probably ask next, measured by surprisal and, over an article, by perplexity. Proposition 1 is
  restated for the logical property, and the paper now says plainly that cohesion is left to the
  Writer and is not tested. The word "statement" is no longer used for a unit of the article. The
  persuasive design specification's reference to Proposition 1 follows. No behaviour changes.
- Bold, italic and code text is no longer cut in the middle of a sentence. A step that opens
  with a bold label ("**1. Clean and dry.** Wash the pan.") stays one sentence, so a pruned
  sentence no longer leaves a stray `**` in the final text. The Drafter is also asked to write
  plain paragraphs, without bold labels or numbers at their start.
- A new setting, `parameters.eps_r` (default 0.3): the edit loop reorders a section's paragraphs
  only when that lowers the section's disjointedness by more than this, so a difference within
  the scoring model's own variation no longer moves the text. Set it to 0 for the
  specification's rule. `shannon check` uses the value recorded with each run, and 0 for older
  runs.

## 0.1.0 - 2026-12-07

The first version: a program that implements the design specification
([`system-design/`](system-design/README.md)) and that a stranger can install, set up with their
own keys and use.

### Installing

- Install with `uv tool install git+https://github.com/ijidak/shannon-writer` or
  `pipx install git+https://github.com/ijidak/shannon-writer`.
- `install.sh` for people who have neither: it checks for Python 3.11 or newer, uses uv if
  present, otherwise pipx, otherwise says how to get one, and installs nothing else.
- CI builds the package, checks that the wheel carries every prompt file, installs it with uv
  and with pipx (from the wheel, from a git address and through `install.sh`), and runs
  `shannon --help` and `shannon doctor --help` on each copy.

### Using

- `shannon`: the interactive harness. Describe a piece, answer the planner's seven questions,
  approve the outline, and get `final.md` and `report.md`. The slash commands `/new`, `/brief`,
  `/plan`, `/draft`, `/edit`, `/final`, `/run`, `/status`, `/report`, `/config`, `/model`,
  `/help`, `/clear` and `/quit` all work.
- `shannon setup`: a guided choice of the writing and scoring models and their keys, through
  OpenRouter (recommended) or direct Anthropic, Google and Cerebras keys. Keys go in a
  `credentials.toml` readable only by you, or stay in your environment variables.
- `shannon doctor`: one tiny request to each configured model, with plain explanations of what
  failed. `--offline` only looks for the keys.
- `shannon config path | show | get | set`: every setting, where each value came from, and which
  keys were found. Settings come from built-in defaults, a user file, a project file and
  environment variables.
- `shannon run --brief brief.toml`: the same run without the interactive screen, with exit
  codes for Converged or Bounded (0), Partial (1) and Rejected or no run (2).
- `shannon check`: the conformance checks of the specification's Table 6, made from a run's
  record alone, with no model call.
- Optional review by a second writing model at the outline, draft and final stages, off by
  default (`review.enabled`, `shannon run --review`).

### How a piece is written

- The brief interview and the Planner (outline checks PL-4 to PL-6), the Drafter, the measure
  stage with its Utility and Disjointedness Scorers, the Restructurer, the Controller with the
  four outcomes (Converged, Bounded, Partial, Rejected), the Stitcher, the Humanizer and the
  final check. Each run leaves a complete record under `.shannon/runs/`.

### Known limits

- Scoring makes hundreds of small requests per piece, and some scoring models reason before they
  answer, so a run costs more in scoring tokens than in writing tokens.
- Two runs of the same brief can differ.
- The OpenRouter route has been tested only against recorded replies, not against the live
  service.
- Developed on macOS and tested on Linux in CI. Windows has not been tried.
