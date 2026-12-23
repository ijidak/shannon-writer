# Architecture

How the `shannon` program is laid out. The behaviour is defined by the specification,
`system-design/shannon-ghostwriter-design-spec.pdf`; this page only says where each part lives.
Keep it current whenever a package gains a module.

## Visual documentation

[The visual guide](../docs/index.html) is a static companion to the Markdown documents in
`docs/`. It runs directly from a checkout, independently of the Python package. The index
corresponds to `docs/README.md`. Other pages use the same stem as their Markdown source.
Shared styles in `docs/guide.css` lay out the diagrams and `docs/art/` holds local SVGs.
`docs/guide.js` adds search and interactive examples. It uses only the content on the page.
Keep the corresponding overview current when a change affects a diagram or example.
`tests/test_visual_docs.py` checks coverage and local links.

## Components of the specification (its Table 3)

The specification's nine components are roles, not modules. This is the package each one will
live in.

| Component | Nature | Package | Notes |
|---|---|---|---|
| Planner | Generating | `shannon_writer.modes` (`planner`) | Calls a writing model from `models` |
| Drafter | Generating | `shannon_writer.modes` (`drafter`) | Calls a writing model from `models` |
| Segmenter | Deterministic | `shannon_writer.core` | Paragraphs and sentences |
| Utility Scorer | Judging | `shannon_writer.modes` (`measure`) | Calls the scoring model from `models` |
| Disjointedness Scorer | Judging | `shannon_writer.modes` (`measure`) | Calls the scoring model from `models` |
| Restructurer | Deterministic | `shannon_writer.core` | The only component that changes the structure |
| Controller | Deterministic | `shannon_writer.core` | Runs the modes, validates, stops, keeps the run record |
| Stitcher | Generating, constrained | `shannon_writer.modes` (`finalize`) | Calls a writing model from `models` |
| Humanizer | Generating, constrained | `shannon_writer.modes` (`finalize`) | Calls a writing model from `models` |

Outside the specification's components:

| Package | Holds |
|---|---|
| `shannon_writer.core` | The data model (structure, brief, outline, run record) plus the deterministic components above |
| `shannon_writer.models` | Clients for the writing models and the scoring model, and the fake clients used in tests |
| `shannon_writer.modes` | The four modes: planner, drafter, measure, finalize |
| `shannon_writer.runner` | Builds the real components of a run from the settings, counts what each model used, and writes `report.md` |
| `shannon_writer.config` | Settings and credentials: defaults, the TOML files, environment overrides, key lookup, `shannon config` |
| `shannon_writer.tui` | The interactive terminal screen (prompt_toolkit and rich) |
| `shannon_writer.projects` | Projects: the corpus of truths, benefits and personas a persuasive run writes from, and `shannon project` |
| `shannon_writer.persuasive` | The persuasive flow, described in [The persuasive flow](#the-persuasive-flow): its parameters, the messages between the Writer, the Reader and the Controller, the append-only run record, the state of a run with its rules, the pieces of a run (negotiation, writing loop, ending, hand-over), the whole run and the writing type `persuasive`, and its report |
| `shannon_writer.setup` | First run: the `shannon setup` wizard and `shannon doctor` |
| `shannon_writer.check` | `shannon check`: finds a run's record folder and prints the conformance checks |
| `shannon_writer.cli` | The `shannon` entry point and its commands: (none), `setup`, `doctor`, `config`, `run`, `types`, `check`, `project` and `record` |

## The components and the flow of a run

For one real run followed through this flow step by step, with the scores and operations of
each pass, see [`docs/walkthrough.md`](../docs/walkthrough.md).

The components, and who calls whom. Solid arrows are calls; dotted arrows are calls the
Controller makes through the interfaces of `core.interfaces`, so it knows no model. Everything
that reaches a model goes through the `models` package, and only to the providers the user
configured.

```mermaid
flowchart TB
    user([You, in a terminal])
    subgraph entry["Entry points"]
        cli["cli.py: shannon"]
        setup["setup: setup wizard, doctor"]
        check["check: shannon check"]
        tui["tui: Harness, Session, Writing"]
        runcmd["tui.run_command: shannon run"]
    end
    subgraph cfg["config"]
        settings["settings, credentials, paths"]
    end
    runner["runner: build_components, report.md"]
    subgraph modes["modes"]
        interview["interview"]
        planner["Planner"]
        drafter["Drafter"]
        measure["Utility and Disjointedness Scorers, Measurer"]
        finalize["Stitcher, Humanizer, Finalizer"]
        review["review (optional)"]
    end
    subgraph core["core: deterministic, no model"]
        controller["Controller"]
        restructurer["Restructurer"]
        segmenter["Segmenter"]
        conformance["conformance checks"]
        model["data model: Brief, Outline, Structure, RunRecord"]
    end
    subgraph models["models"]
        writers["Writer clients: OpenRouter, Anthropic, Google, Cerebras"]
        scoring["Scoring model: checked, cached answers"]
    end
    providers[("Model providers you configured")]
    files[("Project folder: brief.toml, final.md, report.md, .shannon/runs")]

    user --> cli
    cli --> setup
    cli --> check
    cli --> tui
    cli --> runcmd
    tui --> runner
    runcmd --> runner
    setup --> settings
    runner --> settings
    runner --> modes
    runner --> controller
    controller --> segmenter
    controller --> restructurer
    controller --> model
    controller -. calls through interfaces .-> planner
    controller -.-> drafter
    controller -.-> measure
    controller -.-> finalize
    review -. wraps .-> planner
    review -. wraps .-> drafter
    planner --> writers
    drafter --> writers
    finalize --> writers
    review --> writers
    measure --> scoring
    scoring --> writers
    writers --> providers
    controller --> files
    check --> conformance
    conformance --> files
```

The flow of one run, from a description to the two files you read:

```mermaid
sequenceDiagram
    actor U as You
    participant H as Harness or shannon run
    participant P as Planner
    participant C as Controller
    participant D as Drafter
    participant S as Segmenter
    participant M as Measurer and scoring model
    participant R as Restructurer
    participant F as Finalizer
    U->>H: describe the piece
    H->>U: seven interview questions
    U->>H: answers, source material
    H->>P: complete the brief, build the outline
    P-->>H: outline that passes PL-4 to PL-6
    H->>U: approve this outline?
    U->>H: yes
    H->>C: run(brief, outline)
    C->>D: draft (streamed)
    D-->>C: Markdown draft
    C->>S: segment into paragraphs and sentences
    loop edit loop, at most k_max reshuffles
        C->>M: score every sentence and paragraph link
        M-->>C: checked scores
        C->>D: redraft any missing key point
        C->>C: stable? stop
        C->>R: reshuffle
        R-->>C: new structure and operations
    end
    C->>F: stitch, humanize, check (FD-4)
    F-->>C: final text
    C-->>H: outcome, record in .shannon/runs
    H->>U: final.md and report.md
```

With review on and a second writer configured, the Planner and the Drafter are wrapped by
`modes.review` (outline and first draft) and the Finalizer adds a note (final text); the edit
loop is never reviewed (ADR 0017). The harness's `/plan`, `/draft`, `/edit` and `/final` run the
same flow one step at a time (ADR 0014).

## Rules of the split

- Generating and judging components are models, and their output is not trusted: the Controller
  checks every output against a range or an invariant before using it.
- Only the Restructurer changes the structure of the work. A model proposes text and gives
  opinions; it never edits the structure directly (specification, GL-2).
- `core` does not import from `modes`, `models` or `tui`. `modes` use `core` and `models`.
  `runner` uses `core`, `models`, `modes` and `config`, and knows nothing of the screen. `tui`
  and `cli` sit on top.

## The shared data model (`shannon_writer.core`)

Every other package passes these types around, and every component is written against one
interface. Import them from `shannon_writer.core`.

| Module | Holds |
|---|---|
| `core.brief` | `Brief` with its headings and key points, each answer marked supplied or derived (`Origin`). Reads and writes `brief.toml`. Carries `reader_knows` and `reader_wants` (ADR 0002) |
| `core.outline` | `Metric` (statement, scale, version), `UTILITY_SCALE` (the scale utilities are scored on, -1 to 3), `Outline` (the metric plus one `OutlineSection` per section, opening first, each with its `KeyPoint`s and length budget) and `Plan` (what the Planner returns) |
| `core.structure` | `Structure`: the sentence sequence and the paragraph sequence, each `Paragraph` pointing at its slice of the sentences. The four editing operations, the check for Invariants 1 to 5, `same_as` and `stable_hash`. A paragraph can be marked `fixed` in last place (`with_last_paragraph_fixed`, ADR 0023). Also `Sentence`, `UtilityScore` and `Reason` |
| `core.measurement` | The derived quantities of the specification's Section 4.5 as plain functions, `Measurement` (a scored structure plus all of them) and `PairTable` (the links the reorder step reads) |
| `core.parameters` | `Parameters`: the specification's Table 2, with the same field names as the settings file |
| `core.record` | `Operation`, `PassRecord`, `Report` and `Outcome`: the record of a run (the specification's Table 4) |
| `core.interfaces` | One `typing.Protocol` per component: `Planner`, `Drafter`, `Segmenter`, `UtilityScorer`, `DisjointednessScorer`, `Measurer`, `Restructurer`, `Stitcher`, `Humanizer` |
| `core.restructurer` | The Restructurer, stage 2 of the edit loop (Algorithm 3): `reshuffle` (the interface's `(structure, operations)`), `reshuffle_in_detail` (also the notes and the thresholds, as a `ReshuffleResult`) and `DefaultRestructurer`. Reorder by Held-Karp up to `r_exact` paragraphs and by local search above it, prune, split, merge. Plain arithmetic on the scores; calls no model (ADR 0008). A paragraph marked `fixed` stays last: it is never moved, divided or merged, only pruned (ADR 0023) |
| `core.controller` | The Controller: `Controller` and `run` (Algorithm 1, the loop control of Section 5.5, the faults of Table 5), the `Finalizer` interface it is handed for final draft mode, `Progress` events, `RunResult`, and `RunRecord`, which reads a record folder back. Also `is_stable` (Equation 4) and `best_seen`. Deterministic, no model (ADR 0012) |
| `core.errors` | The faults a component raises: `PlanningFault`, `HeadingFault`, `ScoringFault`, `WritingFault` |
| `core.jsonio` | `JsonRecord`: every type above saves to JSON and loads back unchanged |
| `core.segmenter` | `MarkdownSegmenter`, the Segmenter (ME-1): Markdown or plain text to an unmeasured `Structure`, checking the title and headings against the outline (raises `HeadingFault`), and `render` back to Markdown. Also `split_sentences`. Deterministic, no model (ADR 0007) |
| `core.conformance` | The conformance checks of the specification's Table 6, made from a record folder alone: `check_record`, `check_run`, `CHECKS`, `FIXED_PARAGRAPH_CHECK` (made only for a run that fixed a paragraph, ADR 0023), and the results (`Conformance`, `CheckResult`, `Finding`, `Status`). Replays the Restructurer, re-derives each reshuffle step and the stopping condition, and checks the final text. Calls no model (ADR 0015) |

How the types fit together:

- **Nothing changes in place.** Every type is a frozen dataclass. An editing operation returns a
  new `Structure` and leaves the old one as it was. That is what makes a reshuffle atomic (IF-2),
  lets a `PassRecord` keep "the structure before" without copying, and makes measuring unable to
  change the work (ME-7).
- **Scores live on the structure they were given to.** A `Sentence` carries its `UtilityScore`
  once measured and a `Paragraph` carries its disjointedness. `Measurer.measure` returns a
  `Measurement` whose `structure` is the input with scores attached, and the Restructurer reads
  the scores from there. Sentence scores travel with the sentence through the editing operations.
  Paragraph disjointedness describes a link to the paragraph before, so every operation clears
  it (the title keeps its 1).
- **Two kinds of equality.** `==` compares everything, scores included. `same_as` and
  `stable_hash` compare only which sentences the work has and how they are ordered and grouped.
  The edit loop uses the second to notice a structure it has seen before (LP-3).
- **Identifiers.** A sentence keeps its identifier for the whole run. Dividing paragraph `p4`
  gives `p4.1` and `p4.2`; joining `p3` and `p4` gives `p3+p4`.
- **Sections are numbers.** A paragraph's `section` is an index into `Outline.sections`: 0 is the
  opening, whose anchor is the title.
- **The outline carries the metric**, as the Outline message of the specification's Table 4 does.
- **Validation returns lines, faults raise.** `problems()` and `check_invariants()` return one
  line per fault and an empty list when all is well, so the Controller can put them in the
  record. An editing operation the specification forbids raises `StructureError`. A component
  that cannot do its job raises a `Fault`.
- **Interfaces are blocking.** Every method is an ordinary call. A component that sends many
  requests at once does so inside the call.

## The Controller and the run record (`shannon_writer.core.controller`)

`Controller(planner=, drafter=, measurer=, finalizer=, ...)` is handed every component behind its
interface (the Segmenter and the Restructurer default to the real ones) and
`controller.run(brief, record_dir, progress=, should_cancel=)` runs one piece:

1. **Plan**, re-planning up to `r_max` times when the Planner raises `PlanningFault` or the
   outline fails `Outline.problems()` or the optional `outline_check`.
2. **Draft and segment**, asking for the draft again up to `r_max` times on a `HeadingFault`.
3. **The edit loop** of Algorithm 1: measure; redraft missing key points into their sections
   (up to `r_max` rounds); stop when stable (Equation 4), at `k_max` reshuffles, when a reshuffle
   changes nothing, or when it returns a structure seen before (the best one seen is kept).
   A key point still missing when no redraft is left (or whose redraft gave no text) marks the
   run Partial but does not stop the loop: the pass goes on to the stability test and the
   reshuffle as if nothing were missing, so the text delivered is still pruned and ordered. The
   report then holds two notes, the fault and why the loop stopped (ADR 0016).
4. **Finalize** through the injected `Finalizer`, which owns stitching, humanizing and FD-4.

It checks every score before use, recomputes the statistics itself, treats a reshuffle as
all-or-nothing, and only ever builds a text from a structure that has its own valid measurement.
Every run ends as Converged, Bounded, Partial or Rejected. It reports each state change, each
pass and the outcome to the `progress` callback, and asks `should_cancel` between steps.

`controller.run(..., fix_last_paragraph=True)` keeps the last paragraph of the draft (a
conclusion) the last paragraph of the work for the whole edit loop. The Controller marks that
paragraph `fixed` in the structure and names it in `run.json`; the Restructurer reads the mark
and never moves, divides or merges the paragraph, though it still removes noise from it; a
redraft for its section goes in before it. No run sets the option today: it is there for the
persuasive writing flow, whose draft ends with a conclusion and may have no heading. A run
without it writes the same record as before, byte for byte (ADR 0023).

The record folder is all JSON and holds nothing that depends on the clock, so the same scripted
components write the same bytes:

| File | Holds |
|---|---|
| `run.json` | The journal: the writing type (`type`, `outlined`; a record without it reads as `outlined`, ADR 0021), status (`running`, `finished`, `cancelled`, `failed`), the states entered, why the loop stopped and which pass it compared with, every planning and drafting attempt with its feedback, every redraft with its text and new identifiers, every abandoned step, every pass the loop carried on from with key points still missing (`carried_on`, ADR 0016), the hash of each structure the loop had seen. Only in a run that fixed its last paragraph: `fixed_paragraph`, that paragraph's identifier (ADR 0023) |
| `brief.json`, `parameters.json`, `outline.json` | The brief the run used, Table 2, and the accepted outline with its metric |
| `passes/pass-001.json`, ... | One `PassRecord` per measurement of the loop: the structure before, every score and statistic, the pair table, the operations applied, notes |
| `final.json` | The final text, its own measurement (FD-4), the finalizer's notes, and the pass whose structure it was built from |
| `report.json` | The `Report`: outcome, the final structure with its scores, the windowed signal, the paragraphs outside the bands, every pass, counts |

`RunRecord.load(folder)` reads it back. Giving the Restructurer a pass's recorded structure,
measurement and pair table reproduces the next pass's structure (GL-2). ADR 0012 records the
choices: where retries live, what is delivered after each fault, cancelling, and the layout.

## Conformance (`shannon_writer.core.conformance`, `shannon_writer.check`)

`check_record(folder)` loads a record with `RunRecord.load` and makes the checks of the
specification's Table 6 in its order, then one for GL-4 and FD-5 (the run ended and its report
agrees with the pass files). Each check is a plain function of the record that returns pass,
fail (with findings: where, what was expected, what was found) or not applicable (with the
reason, for a run that never reached that part). The checks do not overlap: replay compares
structures; the RS checks re-derive each step and its recorded scores from the operations before
it; the scores check covers ranges and the scores' statistics; the stopping check walks
Algorithm 1 again, including the passes that carried on with a key point missing (ADR 0016).
They follow the program as built where its ADRs depart from the letter of the
specification. `shannon_writer.check.commands` is the command line: it finds the newest run under
`.shannon/runs/` when no folder is given, prints one line per check or JSON, and exits 0, 1 or 2.
ADR 0015 records how each row is read.

A record that fixed its last paragraph gets one more check after those, `fixed-paragraph` (HO-4
of the persuasive writing flow's specification): the paragraph is the last one in every structure
of the edit loop. The reorder and the split and merge checks then leave that paragraph out of
what they expect to be moved, divided or joined. An outline with no heading has one section, so
the plan-spread check does not apply the cap on the opening's share to it (ADR 0023). A record
whose `run.json` says `"type": "persuasive"` gets `plan-spread` as not applicable: its outline was
handed over, not planned, and PL-5 and PL-6 are requirements on the Planner (ADR 0029).

A folder whose `record.jsonl` starts a persuasive run also gets the checks of the persuasive
specification's Table 12 after those (`persuasive.conformance`, ADR 0031), with what a row asks
that the record cannot show printed under its line. An outlined run has no `record.jsonl` and is
checked exactly as before.

## Running a piece (`shannon_writer.runner`)

The layer between the settings and the Controller. It has no screen and never prints.

| Module | Holds |
|---|---|
| `runner.assemble` | `build_components(settings, cache_path)` returns a `Components`: one Writer per configured writing model, the scoring model (`build_scoring_model`, with its answer cache at `cache_path`), the tuning values from the `parameters` section, and the Planner, Drafter, Measurer and Finalizer built over them, each on the writer its `roles` setting names. `Components.assemble(writers, scoring, parameters)` does the same wiring over given clients, which is how tests pass the fake ones. `Components.controller()` hands them to a `Controller` as ADR 0012 asks (`scoring_retries=0`, a Planner with `r_max = 0`, `outline_check=check_outline`, `usage=`). `TrackedWriter` wraps every Writer to count requests and tokens and remember failures; `explain_failure` and `Components.problems()` turn a failure into one plain sentence with what to do next. `SetupProblem` is raised, worded for a person, when a key is missing. With review on (`ReviewSetup`, from the `review` settings) and a second writer, the Planners, the Drafter and the Finalizer are the reviewing wrappers of `modes.review`, sharing one `Components.review_log`; `save_review(record_dir)` writes it beside the record. With no second writer, a note says the run goes on without review. `Components.persuasive_writer` and `Components.reader` are the `TrackedWriter`s of the persuasive type's Writer and simulated Reader, taken from `roles.persuasive_writer` and `roles.reader`; with no second writer the primary writer plays a role that names it, and `Components.persuasive_notes` says one model plays both (the usage table names the two jobs only when `persuasive=True`) |
| `runner.report` | `render_report(result, usage)` writes `report.md` for a person: the outcome and what it means, the final scores, the paragraphs outside the preferred bands, what each pass did, the signal chart, and the requests and tokens of each model. With a `review` log it adds "Review by the second writer": the stages reviewed, by which model, and each critique. `signal_chart` draws the signal of each paragraph before and after as text bars (the specification's Figure 4). `outcome_line` and `exit_code` give the sentence and the `shannon run` exit code of each outcome |

`/edit` and `/final` run the edit loop and the final draft as two steps, although the Controller
runs them as one. `Components.controller(final_draft=False)` gives a Controller whose finalizer
puts the final draft off (`DeferredFinal`) and whose Measurer and Drafter remember their answers
(`MemoMeasurer`, `MemoDrafter`); `Components.controller(repeat=True)` then runs the piece again
with the real Finalizer over those remembered answers, so the loop repeats exactly and only the
final draft is new. ADR 0014 records this.

## The interactive harness (`shannon_writer.tui`)

Typing `shannon` with no command opens the harness in the current folder (see ADR 0003).
`shannon run` drives the same Session without the screen (ADR 0014).

| Module | Holds |
|---|---|
| `tui.session` | `Session`: the project, the model names for the status line, the run state, the command registry and the handler for plain text. `Session.handle(line)` is the only entry point for input. `Session.ask(prompt, on_answer)` shows a follow-up question and gives the next line of input to `on_answer` (nothing blocks, so a test answers by calling `handle` again). `Session.ask_and_wait(prompt)` is the same question for long work that has to wait for the answer (the pause of a persuasive run, ADR 0032): the work thread shows it and waits, `handle` takes the next line as the answer even though work is running, and `cancel_question()` (Ctrl-C at it) gives the work no answer. `Session.stage` is what the status line shows in place of the state while a persuasive run goes on. `Session.start_work(fn)` runs long work, in another thread when the Session is `threaded` (the screen and `shannon run`) and at once otherwise (tests); `busy`, `wait` and `cancel` go with it. Also `RunState` (Ready plus the states of the specification's Figure 3) and `ModelNames` |
| `tui.commands` | `CommandRegistry` and the built-in slash commands with their one-line descriptions. A command with no handler answers "Not built yet."; `registry.attach(name, handler)` gives it one. All the built-in commands have one |
| `tui.builtins` | Handlers for `/help`, `/status`, `/clear`, `/quit` |
| `tui.settings_commands` | `/config` (every setting and where it came from, and the keys found) and `/model` (the three model slots; `/model <slot> [<provider>] <model>` changes one). Also fills the status line's model names from the settings when the harness starts |
| `tui.writing` | `Writing`: the piece a Session is working on (`Piece`: brief, plan, approval, draft, edited work, result, run folder) and every step that moves it forward: the interview started by plain text, completing the brief, the outline table and "Approve this outline? (yes / edit / re-plan)", drafting with streamed text, the run with one line per pass and the signal chart, and writing `final.md` and `report.md`. Handlers for `/new`, `/brief`, `/plan`, `/draft`, `/edit`, `/final`, `/run` and `/report`. It builds its components through `Session.components_factory` (default `runner.assemble.build_components`) |
| `tui.run_command` | `shannon run`: chooses the writing type first (`--type`, `project.toml`, `outlined`) and adds each type's own options; then a threaded Session with a `PlainOutput`, `/run`, answers to questions read from standard input unless `--yes`, and the exit code from the outcome |
| `tui.type_commands` | `/type` (show the type of the next run, or choose one for the session) and `/run`, which fixes the type and calls its run function (for `outlined`, `Writing.run`). `other_type_in_use` is what `/brief`, `/plan`, `/draft`, `/edit`, `/final` and plain text call first: under another type they say in one line that they belong to `outlined` and point to `/run` (ADR 0032) |
| `tui.output` | The `Output` protocol the Session writes to (text, streamed text either iterated or pushed piece by piece, tables, an in-place progress line, clear), `RichOutput` for the terminal, `PlainOutput` for `shannon run` (plain lines) and `RecordingOutput` for tests |
| `tui.project` | `Project`: `brief.toml`, `final.md`, `report.md` in the folder; everything else under `.shannon/`: each run in `.shannon/runs/<date>_<time>/` (the Controller's record, `scoring-cache.jsonl`, `draft.md`, `edit-loop/`) and briefs set aside by `/new` in `.shannon/briefs/` |
| `tui.app` | `Harness`: the prompt_toolkit loop (history, paste, slash completion, status line, Ctrl-C) around a Session; after each line it waits while the Session's work runs, and Ctrl-C then asks the work to stop (when the work is waiting on a question of its own, it reads the answer instead, and Ctrl-C cancels the question). `start()` is what `cli` calls |

The screen never decides anything: it reads a line, calls `Session.handle`, and the Session
writes to its `Output`. Tests drive a `Session` directly, and drive `Harness` with keystrokes
through a prompt_toolkit pipe input.

How one piece flows:

```
plain text ─► interview (modes.interview) ─► brief.toml
/plan  ─► Planner.complete_brief ─► "Use these answers?" ─► Planner.plan ─► outline table
                                                         ─► "Approve this outline?"
/draft ─► Drafter.draft (streamed) ─► Segmenter check ─► draft.md in the run folder
/edit  ─► Controller.run(plan, draft) with the final draft put off ─► pass lines, chart
/final ─► Controller.run again over remembered answers, real Finalizer ─► final.md, report.md
/run   ─► whatever is left of the above; from an approved outline it is one Controller.run
```

## The persuasive flow

The companion specification (`system-design/persuasive-writing/persuasive-writing-flow-design-spec.pdf`)
adds a second way of writing, the `persuasive` writing type, and the **project** it writes from.
This section is the one place that says how the pieces fit. For how to use it, see the
[README](../README.md#persuasive-writing) and [`docs/persuasive-writing.md`](../docs/persuasive-writing.md).

### The roles of the specification (its Table 4)

As in the base specification, these are roles, not modules. The Writer and the Reader are language
models, and the Controller validates what each says before anything changes (RL-5).

| Role | Nature | Where it lives |
|---|---|---|
| Writer | Generating and judging | `persuasive.writer_role.WriterRole`, the one doorway to the model named by `roles.persuasive_writer`; the requests are made by `persuasive.negotiation`, `persuasive.loop`, `persuasive.ending` and `persuasive.handover`, with their prompts in `persuasive/prompts/` |
| Reader | Judging | `persuasive.reader.Reader`, over the model named by `roles.reader`. It is shown only what a real reader would be (RL-1) and keeps nothing between requests (RL-2) |
| Controller | Deterministic | `persuasive.run.run_persuasive` runs the phases. `persuasive.state.RunState` holds the outline, the article, the question log, the gaps and the counters, and refuses a change the specification does not allow. The edit loop and final draft are the `core.controller` Controller of the base specification, as a `PersuasiveController` |
| Recorder | Deterministic | `persuasive.record.RecordWriter`, which appends every turn to `record.jsonl` |
| Human | Outside the system | Prepares the project; answers the pause when the run is attended (`persuasive.run.pause_asker`, `session_pause_asker`) |

### How a run flows through the modules

```mermaid
flowchart TB
    human([You: prepare the project, start the run, answer the pause])
    files[("Project files: project.toml, truths.md, benefits.md, personas/")]
    choose{{"writing_types.choice: choose_type"}}
    outlined["writing_types.outlined: the outlined flow (Planner, Drafter)"]
    subgraph persuasive["shannon_writer.persuasive"]
        run["run: run_persuasive, the Controller of the flow"]
        neg["negotiation: setup, thesis and truths"]
        loop["loop: title, then question, ruling, segment"]
        ending["ending: conclusion, draft verdict, revisions"]
        handover["handover: the draft and its editing brief"]
        final["ending: final_verdict"]
        report["report: report.md, persuasive-report.json"]
        state["state: RunState, the rules and replay"]
        reader["reader: Reader"]
        writerrole["writer_role: WriterRole"]
        rec["record: RecordWriter"]
    end
    loader["projects: load_project once, check_complete"]
    edit["core: the edit loop and final draft"]
    models[("Writer and Reader models you configured")]
    out[("final.md, articles/RUN.md, report.md, .shannon/runs/RUN/record.jsonl")]
    check["persuasive.conformance, persuasive.show: shannon check, shannon record"]

    human --> choose
    files --> loader
    choose -- outlined --> outlined
    choose -- persuasive --> run
    run --> loader
    run --> neg --> loop --> ending --> handover --> edit --> final --> report --> out
    outlined --> edit
    neg -.-> state
    loop -.-> state
    ending -.-> state
    neg --> reader
    loop --> reader
    ending --> reader
    neg --> writerrole
    loop --> writerrole
    ending --> writerrole
    reader --> models
    writerrole --> models
    reader --> rec
    writerrole --> rec
    run --> rec
    rec --> out
    out --> check
```

Read it from the top. The type is chosen before any model is asked (see Writing types below). `run_persuasive`
loads the project once (PJ-6) and checks it is complete (PJ-3), then calls one phase after another.
Each phase asks the Reader and the Writer through their two doorways and applies each reply to the
`RunState` as it is read, so a reply the rules refuse is asked for again. Every request and answer is
appended to the record. The hand-over gives the draft to the edit loop and final draft, which the
outlined flow also ends in. Then the Reader judges the final text, the report is written, and
`shannon check` and `shannon record` read the record afterwards, with no model.

The harness runs the same flow. `tui.session` runs the flow in the background and asks the
pause through `Session.ask_and_wait`; `persuasive.stages` turns the run's state into the stage shown on the
status line; `runner.assemble` builds the Writer and Reader models. These are described with the packages they
belong to, above and below.

### Projects (`shannon_writer.projects`)

The persuasive flow reads a **Project** (the specification's Definition 1): truths, benefits and
personas prepared in advance. It is the project folder of ADR 0003, with the corpus in a few files
at the top (ADR 0020). The package calls no model.

| Module | Holds |
|---|---|
| `projects.model` | `ProjectContent`, a frozen snapshot of the name, type, defaults, `[persuasive]` table, truths, benefits and personas, with its `version` (12 hex characters of a SHA-256) and `to_dict()` for the run record; `Problem`, which names a file and a line |
| `projects.loader` | `load_project(folder)`: reads `project.toml`, `truths.md`, `benefits.md` and `personas/*.md`, never writes, and collects every problem found |
| `projects.check` | `check_complete(content, type, min_truths)`: one plain line per problem for a type (PJ-3) |
| `projects.starter` | The starter files and `write_starter`, the only code that writes a corpus file, and never over one |
| `projects.commands` | `shannon project check`, `show` and `init`, and `describe_project`, which `/project` uses |

A run loads the project once and keeps that snapshot (PJ-6); `final.md`, `report.md` and
`.shannon/` are outputs, not corpus, so writing them is not a change to the project (PJ-7).

### Writing types (`shannon_writer.writing_types`)

The companion specification (`system-design/persuasive-writing/`) gives every run a writing
type, which decides how its draft comes to exist (WT-1 to WT-7). ADR 0021 records the choices.

| Module | Holds |
|---|---|
| `writing_types.base` | `WritingType`: a name, a one-line description, what it needs from a project, a run function, and optional hooks for `shannon run` (`add_options` through an `OptionAdder`, `check_inputs`, `input_lines`). `RunContext`: what a run function gets (the Session, with the project's paths, the output and the cancel event; `settings()` on demand; the type's options; `start_work` and `finish` for the outcome). `TypeRegistry`, and `UnknownTypeError`, which lists the types |
| `writing_types` (package) | `REGISTRY`, `register()`, and `BUILTIN_TYPES`, the modules that define the built-in types, imported the first time the registry is used |
| `writing_types.choice` | `choose_type`: the type given (`--type`, `/type`), else the `type` key of `project.toml`, else `outlined`; `project_default_type` reads only that key; `TypeChoice` says where the type came from |
| `persuasive.run` | `persuasive`, the second built-in type (`WRITING_TYPE`, listed in `BUILTIN_TYPES`): its options for `shannon run` (`--persona`, `--benefit`, `--truth`, `--length`, `--attended`) and its run function, which runs `run_persuasive` in the session's long work. ADR 0030 |
| `writing_types.outlined` | `outlined`, the default: its run function is `Writing.run`, unchanged, and its `shannon run` hooks are the brief check and the "Brief:" line the command always had |
| `writing_types.commands` | `shannon types` (WT-7) |

```
shannon run --type NAME / /type NAME ─┐
project.toml  type = "NAME"           ├─► choose_type ─► WritingType.run(RunContext)
(nothing)     outlined                ┘                    outlined: Writing.run, as before
                                                           persuasive: run_persuasive
```

The type is fixed before any model is asked, and an `outlined` run records it as `type` in
`run.json`, through the Controller's `writing_type` attribute.

### The modules of `shannon_writer.persuasive`

The persuasive flow is built in `shannon_writer.persuasive`. The messages and the record are the
foundations the rest of it is written against (ADR 0022), and the state is where the rules of
the specification are enforced, once, for everything that calls a model (ADR 0025). None of them
calls a model.

| Module | Holds |
|---|---|
| `persuasive.messages` | One frozen dataclass per message of Table 9: `ReaderRequest`, `ReaderVerdict`, `ReaderQuestion`, `Selection`, `Proposal`, `NegotiationDecision`, `Ordering`, `Ruling` (with `RulingKind`, the seven rulings, and `NewPart`), `Segment`, `Rewrite`, `Pause`, `EditingBrief`; also `Part` (a part of the outline), `TruthText` and the reserved part identifiers `TITLE` and `CONCLUSION`. Each refuses to be built when not well formed (the first half of PI-1) by raising `MessageError` |
| `persuasive.record` | `RecordWriter(path, clock)`, which appends one JSON line per entry to `record.jsonl` and flushes it, and `read_record(path)`, which checks the sequence and reports a last line cut short (`RecordContents`). `EntryKind` (twenty-one kinds), `Actor`, `Entry`, `RecordError` |
| `persuasive.parameters` | `PersuasiveParameters`, the limits of Table 3 |
| `persuasive.state` | `RunState(project, parameters)`: the selection, the agreement, the outline with its pointer, the article, the question log, the gaps and the counters (Section 4.2), changed only through operations that take the messages and raise `StateError`, naming the requirement, when the specification does not allow the change. Negotiation: `select`, `begin_start`, `propose`, `thesis_answer`, `decide`, `order`, `truths_answer`. Writing loop: `start_outline`, `write_title`, `log_question`, `apply_ruling` (the seven rulings, returning a `RulingEffect`), `strengthen_segment`, `reorder_planned`, `resolve_pause`, `stop_consulting`, `write_segment`. Ending: `add_conclusion`, `draft_verdict`, `begin_revision`, `revise_segment`, `add_verdict_gap`, `hand_over`. `copy()` gives a copy that changes independently, to try an operation on. `check_invariants` tests Invariants 1 to 3, `render_article` gives the Markdown, and `replay` rebuilds the state from a record's entries alone (RC-4), raising `ReplayError` when the record is not one the rules allow |
| `persuasive.reader` | `Reader(writer, soul_document, record, retries)`, the simulated Reader of one persona, with its four requests `thesis`, `truths`, `question` and `verdict` (Table 6). Each returns a `ReaderReply` (the answer and its record entries). `reader_prompt(request)` builds the exact prompt of a request: a fixed system prompt for the kind and a user message of the soul document and the kind's content as marked material, nothing else (RL-1, RL-2). A reply that is not well formed is asked again as it was first sent, up to `t_max` times; `ReaderFault` when the tries run out |
| `persuasive.writer_role` | `WriterRole(writer, record, retries)`, whose `ask(name, prompt_file, payload, schema, read)` is how every part of the flow asks the Writer for anything: `writer.md` and the request's prompt file as the system prompt, the payload as marked material, the reply checked by `read` and asked for again with the reason up to `t_max` times; `WriterRoleFault` when the tries run out |
| `persuasive.ending` | The last phase of drafting: `run_ending` writes the conclusion (EN-2, EN-3), asks the Reader's verdict on the whole draft (EN-4), and after a *no* has the Writer rewrite the segments the reasons point at, in place, up to `max_revisions` passes (EN-5, EN-6), recording a reason no truth can address as a gap (EN-7). It stops where `state.hand_over()` is possible. `final_verdict` asks the same question of the final text after the edit loop and only records it (HO-6). `introduction` is the step that does nothing (EN-1). Faults follow Table 11 |
| `persuasive.stages` | `stage_of(phase, final_verdict_asked)`: the name of the stage (a state of Figure 2) shown on the harness's status line, from the run's own `RunState.phase`. The watched record in `persuasive.run` reads it as each entry is written and calls `run_persuasive`'s `on_stage`. ADR 0032 |
| `persuasive.show` | `shannon record`: `find_run` (a name, a path, or the newest run folder), `summarize` (one short line per entry, never the text of a segment) and `render`; `--json` prints the raw lines. ADR 0032 |
| `persuasive.estimate` | `estimate(parameters, truths)` and `estimate_lines(figures, settings)`: how many requests a persuasive run can make, worked out before it starts, with no request and no file read. The Reader's most is Proposition 3 (Equation 2) and the expected figures are Equations 3 and 4 over Equation 1's starting outline; the Writer's most is not in the specification and is counted as Equation 3 counts. `shannon run --type persuasive --estimate` prints it and exits; a real run prints it first. ADR 0033 |
| `persuasive.fakes` | `FakeReader` and `FakeWriterRole`, the two roles over a scripted `FakeWriter`, for tests |
| `persuasive.handover` | `hand_over(state, writer, record, components, run_folder)`: Algorithm 4, lines 8 and 9. `editing_plan` builds the editing brief of Table 8 and the `Plan` the Controller reads; a `PersuasiveController` (`run.json` says `"type": "persuasive"`) runs the edit loop and the final draft on the rendered draft with the conclusion fixed last and no outline check; `PersuasiveDrafter` has the Writer redraft a missing key point from truths (HO-5, a `redraft` entry); `trace` gives the truths of every final paragraph (HO-7) and the answers the edit separated from their questions (RC-6). ADR 0029 |
| `persuasive.loop` | `write_draft(state, reader, writer, record, ask_pause=, should_cancel=, agreement_seq=)`, the writing loop (Algorithm 3): it sets the starting outline, has the title written, and then consults the Reader, has the Writer rule on the question and has one segment written, until a consultation leaves no planned part. Four requests to the Writer, each with its prompt file (`loop-title.md`, `loop-ruling.md`, `loop-segment.md`, `loop-strengthen.md`); a reply is applied to the state as it is read, so what the state refuses is asked for again. It asks at the pause through `ask_pause`, follows Table 11 on a fault, and returns a `LoopResult` (`LoopEnd`: `finished`, `stopped`, `writer_failed`, `cancelled`) |
| `persuasive.negotiation` | Setup and negotiation, the first phase of a run (Sections 5.2 and 5.3, Algorithm 2): `setup_and_negotiate(state, make_reader, writer, record, rng=, fixed=, should_cancel=)` has the Writer fix the benefit, persona and promise (`setup_selection`, IN-4), then runs the starts, the thesis and truth negotiations and their limits (`negotiate`, NG-1 to NG-8), drawing each starting truth from the random source passed in. It returns a `NegotiationResult`: agreed (the `Agreement` and its entry, ready for `start_outline`), or rejected with the reason `no agreement` or `fault`, or cancelled; never more than `2 * max_starts * max_rounds` Reader requests (Proposition 1). `fixed_choices` puts a run's values over the project's defaults |
| `persuasive.run` | `run_persuasive(root, settings, options=, make_components=, ask_pause=, should_cancel=, say=, seed=)`: one whole run (Algorithm 1). It loads the project once (PJ-6), refuses an identifier the project lacks, resolves the limits (PJ-5), creates the run folder and builds the models, writes `run_start` (with the seed of the run's draws), checks completeness (PJ-3), then calls `setup_and_negotiate`, `write_draft`, `run_ending`, `hand_over` and `final_verdict` and follows each way they can end; it writes `run_end`, `final.md`, `articles/<run>.md`, `report.md` and `persuasive-report.json`, and never the corpus (PJ-7). `combine_outcome` is the outcome table of `docs/harness.md`. Progress lines come from the record as it is written (`_WatchedRecord`). Also the writing type `persuasive` (`WRITING_TYPE`). ADR 0030 |
| `persuasive.report` | `build_report(ReportFacts)` gathers what RC-6 adds to the base report from the state, the record and each piece's result, as JSON (`persuasive-report.json`); `render_report(data, base)` writes it as Markdown for `report.md`, with the three facts of Section 8 at the top and the edit loop's own report after it |
| `persuasive.conformance` | The checks of the persuasive specification's Table 12, one per row (`PERSUASIVE_CHECKS`), made from the run folder alone (`record.jsonl`, `persuasive-report.json`, and the edit loop's `final.json` and `run.json`). `is_persuasive_run(folder)` recognizes a run by its record; `check_persuasive_run(folder, earlier=)` makes the base checks of Table 6 on its edit loop, then these, as a `PersuasiveConformance`; each `PersuasiveCheckResult` names what its row asks that the record cannot show (`not_checkable`). `replay` is one check; the others look at what replay cannot see: the Reader's requests, the draws against the seed, the written parts, the truths behind each segment, the pause, the hand-over, the report, the record. `compare_copies` compares an earlier copy of a record (RC-2). ADR 0031 |
| `persuasive/prompts/` | The Reader's `reader.md` and `reader-thesis.md`, `reader-truths.md`, `reader-question.md`, `reader-verdict.md`, and the Writer's `writer.md`, as editable Markdown files, the negotiation's five `negotiation-*.md` files, the writing loop's `loop-title.md`, `loop-ruling.md`, `loop-segment.md` and `loop-strengthen.md`, and the ending's `ending-conclusion.md`, `ending-revision.md` and `ending-gaps.md`, and the hand-over's `handover-redraft.md` |

`docs/run-record.md` lists every entry kind with its actor, its data and what its `refs` name. It
is the contract between the parts of the flow that write the record and those that read it.
`docs/persuasive-state.md` describes the state: every operation, what it refuses, and the entry
it is recorded as.

The Reader and `WriterRole` are the only parts of the flow that call a model, and both go
through `modes._prompting.ask_json`. The Reader writes the `reader_request` entry before each
request and the `reader_answer` after it; both write a `retry` entry for each failed attempt that
is tried again and one `fault` entry when a request fails for good, and leave what to do about it
to the caller (Table 11). The entry of a Writer's result (a `proposal`, a `ruling`, a `segment`)
is written by the caller, which knows its refs. ADR 0024 records the choices.

### The decisions

The ADRs this flow added, in the order the work was done (they are a history; read them for why, not for the current layout):

| ADR | Records |
|---|---|
| [0020](adrs/0020-project-corpus.md) | The project corpus: the files, how they are loaded and versioned, what makes a project complete |
| [0021](adrs/0021-writing-types.md) | Writing types: how a run's type is chosen and what its run function is given |
| [0022](adrs/0022-persuasive-messages-and-run-record.md) | The messages and the run record |
| [0023](adrs/0023-fixed-last-paragraph-and-no-headings.md) | A paragraph fixed in last place, and a work with no heading |
| [0024](adrs/0024-reader-and-writer-roles.md) | The Reader and the Writer: what the Reader is shown, and how a failed request is repeated |
| [0025](adrs/0025-persuasive-run-state.md) | The state of a run: its rules and replay |
| [0026](adrs/0026-setup-and-negotiation.md) | Setup and negotiation |
| [0027](adrs/0027-persuasive-writing-loop.md) | The writing loop |
| [0028](adrs/0028-ending-and-verdicts.md) | The ending and the verdicts |
| [0029](adrs/0029-handover-to-editing.md) | The hand-over to editing and the final draft |
| [0030](adrs/0030-persuasive-run.md) | The whole run and its outcome |
| [0031](adrs/0031-persuasive-conformance.md) | The checks of the persuasive specification's Table 12 |
| [0032](adrs/0032-persuasive-in-the-harness.md) | The persuasive run in the harness, the pause asked on screen, and `shannon record` |

## Settings and credentials (`shannon_writer.config`)

| Module | Holds |
|---|---|
| `defaults.py` | Every default: providers, one writing and one scoring model each, key variables, roles (including the persuasive type's Writer and Reader), review, Table 2 parameters, the persuasive limits of Table 3. The only place that names models |
| `schema.py` | The table of every setting (name, type, bounds, environment variable) and value checking |
| `paths.py` | Where `config.toml`, `credentials.toml` and `.shannon/config.toml` live |
| `settings.py` | The typed `Settings` object and `load_settings()`. Precedence: defaults, user file, project file, environment |
| `credentials.py` | Key lookup (environment, then `credentials.toml`), the permission check, `store_key` |
| `edit.py` | Changes one setting in a TOML file and keeps its comments |
| `commands.py` | `shannon config path`, `show`, `get`, `set` |
| `errors.py` | `SettingsError`, the one error, worded for a person |

The limits of the persuasive flow (Table 3 of its specification) are the `persuasive.*` settings. `shannon_writer.persuasive.parameters` holds `PersuasiveParameters`, which takes a value from the run, the project or the settings, nearest first (PJ-5), checks the ranges, and sizes the starting outline (Equation 1).

Other packages get models, keys and tuning values only from `load_settings()`. See ADR 0004.

## First run (`shannon_writer.setup`)

| Module | Holds |
|---|---|
| `setup.wizard` | `SetupWizard`: route, key, primary writer, optional second writer, scorer; then writes `config.toml` and stores typed keys. `SetupOptions` holds answers given as flags. `needs_setup()` tells bare `shannon` to run it first |
| `setup.doctor` | `check_settings()` and `run_doctor()`: one row per configured model with key, request result and time |
| `setup.probe` | `Clients` (the functions that reach providers, swapped for fakes in tests) and `probe()`, the one tiny request |
| `setup.asker` | `Asker`: `ConsoleAsker` (prompt_toolkit, hidden key input) and `ScriptedAsker` for tests |
| `setup.configfile` | Sets and removes several settings in a TOML file at once, keeping comments, and checks the result loads |
| `setup.commands` | The `shannon setup` and `shannon doctor` command lines |

See ADR 0011.

## The writing-model clients (`shannon_writer.models`)

Every generating component reaches a language model through one interface, `Writer`
(`models/writer.py`): a system prompt and messages in, text out, whole (`write`) or streamed
(`stream`), with an optional temperature, output-token limit and JSON schema. Replies carry input
and output token counts, and the parsed value for a JSON request. Calls block, and one Writer can be
shared by many threads (the scorer's thread pool).

| Module | Holds |
|---|---|
| `writer.py` | `Writer`, `Message`, `WriterReply`, `WriterStream`, JSON-reply parsing |
| `errors.py` | The typed errors: `AuthenticationError`, `InsufficientCreditError`, `UnknownModelError`, `RateLimitError`, `NetworkError` (`UnavailableError`), `RequestError`, `InvalidJSONError` |
| `_http.py` | What the adapters share: httpx client, retry with a growing delay, server-sent events, error mapping, logging without text or keys |
| `openai_compat.py` | The OpenAI-style chat-completions protocol |
| `openrouter.py` | `OpenRouterWriter` (optional `providers=["cerebras"]` routing) and `list_openrouter_models()` |
| `anthropic.py` | `AnthropicWriter` (Messages API) |
| `gemini.py` | `GeminiWriter` (`generateContent`) |
| `cerebras.py` | `CerebrasWriter` |
| `factory.py` | `build_writer(provider, model, api_key, ...)` and `PROVIDERS` |
| `fake.py` | `FakeWriter`, the scripted Writer for tests |
| `scoring.py` | The scoring model: `ScoringModel` (`ask`, `ask_many`, `usage`), `Question` (rating, choice, yes/no), `LLMScoringModel` over any Writer, `AnswerCache`, `InvalidAnswerError`, `build_scoring_model(settings, cache_path)`, `FakeScoringModel` |
| `prompts/scoring.toml` | Every word of the scoring model's wrapper prompt |

The clients hold no model names and do not read settings; `shannon_writer.config` passes the
provider, model and key to `build_writer`. ADR 0005 records the choices (httpx rather than
provider SDKs, Gemini's `generateContent`, how JSON and temperature are handled).

## The scoring model (`shannon_writer.models.scoring`)

The Utility and Disjointedness Scorers will ask their questions through `ScoringModel.ask
(instructions, context, questions)`, which returns one checked, typed answer per question.
`LLMScoringModel` builds one prompt (wording from `prompts/scoring.toml`), asks the Writer for JSON
at temperature 0 against a schema built from the questions, checks the reply (GL-3, IF-1), asks
again with the problems listed up to `max_tries` tries, and caches every answer in a JSON Lines
file keyed by a hash of the model, the prompt wording and the request (IF-5). `ask_many` runs a
batch on a bounded thread pool and keeps the order (IF-2). `build_scoring_model` reads the
`scorer` settings and `parameters.t_max`. ADR 0006 records the choices.

## Planning (`shannon_writer.modes.interview`, `shannon_writer.modes.planner`)

| Module | Holds |
|---|---|
| `modes.interview` | `BriefInterview`: the seven questions as a screenless state machine (`next_question`, `answer`, `skip`, `finished`, `add_source_material`, `brief`). Parses the kind-and-length answer and list answers |
| `modes.planner` | `ModelPlanner` (the `Planner` interface): `complete_brief` (derive and mark what was skipped), `build_outline`, `plan_once` (one attempt, raises `OutlineRejected` with the faults), `plan` (re-plans up to `r_max`). Also the arithmetic checks `spread_faults` (PL-5), `opening_faults` (PL-6) and `check_outline`, `metric_for`, `describe_derived` and `replan` |
| `modes/prompts/` | The planner's system prompts as editable Markdown files |

Every model reply is JSON, checked by the planner itself and asked for again up to `t_max` times.
The headings always come from the brief, never from the model's reply. ADR 0009 records the
choices.

## The measure stage (`shannon_writer.modes.measure`)

Stage 1 of the edit loop (specification Section 5.3, Algorithm 2).

| Name | Holds |
|---|---|
| `ModelUtilityScorer` | The `UtilityScorer`: one request per body sentence, sent as one `ask_many` batch, asking the gain (0 to 4), the noise reason, the repeated sentence and one yes/no per key point of the section. Utility is gain - 1. Titles and headings get `ANCHOR_SCORE` without a request. Then the second look (ADR 0016): for each key point no signal sentence was credited with, one request with the whole section numbered asks whether its sentences together convey the key point and which signal sentence carries most of it; a yes with a named sentence credits that sentence. No request when nothing is missing |
| `ModelDisjointednessScorer` | The `DisjointednessScorer`: one request per distinct pair (form, goal, title and the two texts), a rating on the prompt file's scale (0 to 10 as shipped) divided by its top step. A word-for-word repeat is 0 without a request |
| `ModelMeasurer` | The `Measurer`: `measure` scores every sentence and every paragraph link, checks each score (GL-3, IF-1), attaches them to a copy of the structure and returns `Measurement.of(...)`; `pair_table` scores `PairTable.required_pairs` as one batch |
| `MeasurePrompts`, `prompts/measure.toml` | Every word the two scorers and the second look send: instructions, context templates, questions and scale steps |
| `UTILITY_VALUES` | The utilities the scorer gives, -1 to 3, from `core.outline.UTILITY_SCALE`, which the Planner records as the metric's scale |

The brief and the text go only in the request's context, never in the instructions (IF-6). The
measurement and the pair table send identical requests for the same link, so the scoring model's
cache answers the second. ADR 0010 records the scale, the anchors and the other choices.

## Drafting and finalizing (`shannon_writer.modes.drafter`, `shannon_writer.modes.finalize`)

| Module | Holds |
|---|---|
| `modes.drafter` | `ModelDrafter` (the `Drafter` interface): `draft(outline, brief, feedback=())` streams the whole piece as Markdown to an `on_text` callback (DR-1, DR-2); the feedback is a `HeadingFault`'s lines. `redraft(key_points, section, surrounding_text, brief)` writes the fewest sentences that state the key points (one short paragraph, ADR 0016), heading lines removed |
| `modes.finalize` | `ModelStitcher` and `ModelHumanizer` (the `Stitcher` and `Humanizer` interfaces), which get one text per body paragraph from the model as JSON and put the Markdown together in code. `structural_faults`, `measured_faults` and `final_check` (FD-4). `Finalizer`, the one callable the Controller is given: stitch, humanize, check, retry up to `t_max`, fall back to the stitched text; returns `FinalDraft(text, measurement, notes)` |
| `modes._prompting` | Shared by every generating mode: `load_prompt`, `material` (marked blocks, IF-6), `json_object`, `ask_json` (checked JSON replies, asked again with the reason; `on_unusable` reports each unusable reply, which the persuasive flow records) |
| `modes.review` | Review by a second writer (ADR 0017). `ModelReviewer` asks the reviewer's writing model for a `Critique` (summary and points, JSON) of an outline, a first draft or the final text. `ReviewingPlanner`, `ReviewingDrafter` and `ReviewingFinalizer` wrap the components the Controller is handed: the first two revise once per round through `ModelPlanner.revise` and `ModelDrafter.revise` and keep the original when the revision fails its checks or changes a heading; the third adds a note and changes no text. `redraft` and the Measurer are never wrapped, so no review happens inside the edit loop. `ReviewLog` keeps every round and writes `review/` |
| `modes/prompts/` | `drafter-draft.md`, `drafter-redraft.md`, `drafter-revise.md`, `stitcher.md`, `humanizer.md`, the editable list of machine-sounding patterns `humanizer-patterns.md`, and the reviewer's `reviewer-outline.md`, `reviewer-draft.md` and `reviewer-final.md` |

Each component is handed its Writer, so the Drafter, Stitcher and Humanizer can be different
models. The final check looks at paragraphs and headings first, with no model, and measures only
if they pass. ADR 0013 records the choices and the two cases where the edited structure, written
out as it stands, replaces the stitched text.

## Installing and documentation (ADR 0018)

The program is distributed from its GitHub repository, not from a package index. Users install
it as a tool in its own environment, with `uv tool install git+https://github.com/ijidak/shannon-writer`
or `pipx install git+https://github.com/ijidak/shannon-writer`; `install.sh` at the repo root
does the same for people with neither, by choosing uv or pipx and running one command. The wheel
is built by hatchling and must carry the prompt files under `modes/prompts/`,
`models/prompts/` and `persuasive/prompts/`, which the program reads at run time.

| File | Holds |
|---|---|
| `install.sh` | POSIX shell. Checks for Python 3.11 or newer, uses uv, else pipx, else says how to get one; runs one install command; never installs uv or pipx, asks for a key or uses elevated rights |
| `scripts/check_wheel.py` | Fails if a built wheel lacks a prompt file or the `shannon` command |
| `scripts/smoke-test.sh` | Runs `shannon --version`, `--help`, `doctor --help`, `check --help` and more on an installed copy, in a temporary settings folder |
| `.github/workflows/ci.yml` | Job `test` (ruff and pytest on Python 3.11 and the newest) and job `install` (build, check the wheel, install with uv and pipx from the wheel and from a git address and through `install.sh`, then smoke-test each). On a push to `main`, `install-from-github` runs the README's own commands |
| `README.md` | The user guide, after the author's own opening sections, in the order: what it does, install, first run, quick start, using the harness, `shannon run`, projects, settings, providers, the scoring model, review, what to expect, what leaves your machine, troubleshooting, upgrade and uninstall |
| `docs/` | The detail behind the README and the developer material: settings reference (`docs/settings.md`, which `tests/test_config_docs.py` checks against the code), the brief format, the harness, setup and doctor, review, checking a run, component internals, Python API, development |
| `examples/persuasive-cast-iron/` | A complete, made-up project for the persuasive flow: the example in `docs/projects.md`, the project the specification's worked example can be followed in, and the input of the first real run. `tests/test_example_project.py` checks it is complete |
| `CHANGELOG.md` | One entry per version |

## Status

Built: the package layout, the `shannon` command surface, the interactive harness with every
slash command, `shannon run`, settings and credentials with `shannon config`, `shannon setup`
and `shannon doctor`, the writing-model clients, the scoring-model client, the shared data model
and component interfaces in `core`, the Segmenter, the Restructurer, the Controller with its
run record, the brief interview, the Planner, the measure stage (both scorers and the Measurer),
the Drafter, the Stitcher, the Humanizer and finalization in `modes`, the `runner` that wires
them from the settings and writes the report, `shannon check` with the conformance checks, review
by a second writer at the outline, the first draft and the final text, tests and CI. A whole
piece runs end to end, from a description to `final.md` and `report.md`. The persuasive writing type is built too: projects, writing types, the Writer and the Reader, the record, the checks of its specification, the harness and `shannon record`. No real run of it has been made yet. A stranger can install it
from GitHub with uv, pipx or `install.sh`, set it up with `shannon setup` and read the README
alone; CI installs it each of those ways.

## Decisions

See `architecture/adrs/`. The ADRs of the persuasive flow, 0020 to 0032, are listed as a table under [The persuasive flow](#the-persuasive-flow). 0001 records the Python stack. 0002 records the two brief fields and
the "known" reason that the specification does not have. 0003 records how the harness screen is
split from the Session and where a project keeps its files. 0004 records settings and
credentials. 0005 records the writing-model clients. 0006 records the scoring-model client. 0007
records how the Segmenter splits paragraphs and sentences, and where that departs from
Definition 1. 0008 records how the Restructurer breaks ties, searches large sections, handles a
zero median signal and reports what it declined to do. 0009 records the Planner and the brief
interview. 0010 records the measure stage: the utility scale, how titles and headings are
scored, and how the scorers ask. 0011 records the setup wizard and the doctor. 0012 records the
Controller: where retries live, what is delivered after each fault, what cancelling means, and
the layout of the run record. 0013 records the Drafter, the Stitcher, the Humanizer and
finalization. 0014 records the end-to-end run: how the Session asks questions and runs work off
the input thread, how `/edit` and `/final` split one Controller run, where the run's files go,
and what `shannon run` does. 0015 records how the conformance checks read Table 6 and what they
report for runs that end early. 0016 records the changes made after the first real run: the
second look before a key point is called missing, single-claim key points from the Planner, the
shorter redraft, and missing key points no longer stopping the edit loop, which departs from
the letter of the specification. 0017 records review by a second writer: where it is allowed,
where it is not (the edit loop), and why.
0018 records the install flow and the user documentation: uv, pipx and `install.sh` as the supported
ways in, why there is no package index release, how the README and `docs/` are split, and the CI
job that installs the program each way. 0019 records two fixes made after two real runs: the
Segmenter no longer splits a sentence inside Markdown emphasis or after an enumerator, and the
reorder margin `eps_r`, an addition to Table 2, stops a section being reordered on a fall in cost
smaller than the scorer's own variation. 0020 records the project corpus for the persuasive flow:
the files, how they are loaded and versioned, what makes a project complete, and why the files a
run writes into the folder do not break PJ-7. 0021 records writing types: how a run's type is
chosen (`--type` or `/type`, then `project.toml`, then `outlined`), what a type's run function is
given, and that an `outlined` run records its type as a field of `run.json`. 0022 records the messages and the run record of the
persuasive flow: what a message checks itself, the identifiers, the title and conclusion as
segments, the record file, and how a line cut short is read. 0023 records how the edit loop keeps a paragraph fixed in last place (a mark
on the paragraph, so that replay still needs only the pass record) and what a work with no
heading needed, both for the persuasive writing flow. 0024 records the Reader and the Writer of the
persuasive flow: what the Reader is shown and how a test checks it, why a failed Reader request is
repeated unchanged while a failed Writer request is asked again with the reason, how a model's
own failure counts, and what each role writes to the record. 0025 records the state of a
persuasive run: that it enforces the order of the writing loop, how a strengthen and a revision
pass are applied, what one segment is, and what replay checks. 0026 records setup and negotiation: why
setup is its own request before the Reader exists, what the Writer is shown, the checks that keep
a revision from repeating what the Reader refused, and that the phase ends at agreement, before
the outline. 0027 records the writing loop of a persuasive run: that a reply is applied to the state as it is read, how the ruling reply walks the tests of Table 7 in order, what the Writer is shown for each request, and what the loop does at the pause, on a fault and when cancelled. 0028 records the ending: how a verdict, a revision pass and a gap are written, why the final verdict is only recorded, and how it replays. 0029 records the hand-over of a
persuasive draft to the edit loop: how Table 8 becomes a brief and an outline, the Controller
built without the Planner's checks, the redraft written by the Writer, why `plan-spread` does not
apply to a persuasive record, how each paragraph is traced to its truths, and a conclusion
removed whole as a question for the specification. 0032 records the persuasive run in the harness: the pause asked through the session (`ask_and_wait`) so that a run started from the screen is attended, why Ctrl-C at that question means wrap up, the status line's stages taken from the run's state, `shannon record`, and the commands of the outlined type under another type. 0033 records the request estimate (`--estimate`): what it counts, that the Writer's bound is derived and not the specification's, and that the edit loop gets no figure.
