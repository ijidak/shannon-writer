# 0030. A persuasive run from start to result, and the writing type `persuasive`

Status: accepted (2026-12-20)

## Context

The pieces of the persuasive flow were built one at a time (ADRs 0024 to 0029): the roles, the
state, setup and negotiation, the writing loop, the ending and the hand-over. Nothing joined them,
and `persuasive` was registered by a placeholder that said "not built yet". The specification
gives the whole run as Algorithm 1, its outcomes in Section 8 and Table 11, and its report in
RC-6. This record covers `persuasive/run.py`, which joins the pieces and registers the type, and
`persuasive/report.py`, which writes the report. It records what the specification and the
pieces left open.

## Decision

### 1. The order of a run

`run_persuasive` loads the project once, refuses an identifier the project lacks, resolves the
limits, creates the run folder, builds the models, writes `run_start`, and only then checks
completeness (PJ-3). The task description put the check before the run folder; `docs/run-record.md`
(already on `main`) and Algorithm 1, line 1 ("record τ, P and its version; check that P is
complete") put the record first, so a Rejected run on an incomplete project still has a record
(RC-5): `run_start`, then `run_end` with the reason `incomplete project` and nothing between them.
No model is asked before the check either way.

Three problems are "no run" instead (exit 2, no run folder, no record), because there is nothing
for a record to name yet: an option naming an identifier the project lacks, limits that are out of
range or unknown (a bad `[persuasive]` table), and models that cannot be built (a missing key,
`SetupProblem`). The run folder made for the models is removed again in the last case, as an
outlined run does.

### 2. The outcome

`combine_outcome` turns how the pieces ended into one outcome. The table is in `docs/harness.md`
("The outcome of a persuasive run"). The rules:

- **Rejected** when no article exists: an incomplete project, no agreement, a fault in setup or
  negotiation, the Writer failing before any body segment, or a stop before any body segment. A
  title alone is not an article, so "a request failed before any segment was written" (Section 8)
  is read as any *body* segment; the state refuses to hand over a draft with none (HO-1).
- **Partial**, delivered as it stands, after a *stop* at the pause or a cancel (Ctrl-C) during the
  writing loop or the ending, once a body segment exists (WL-11). No further stage runs: no
  ending, no hand-over, no final verdict.
- Otherwise **the edit loop's outcome**, made Partial when a fault cut the drafting short (a
  Reader or ruling fault in the loop, a Writer fault at a segment, the conclusion or a revision).
  A Rejected edit loop delivered nothing, so it stays Rejected.
- A missing verdict, a *no*, a gap or the pause never changes the outcome (Section 8); they are
  reported.

The `run_end` reason is one of `incomplete project`, `no agreement`, `fault` and `stopped`. A
cancel uses `stopped`, as `NegotiationResult` already does, and a note says which it was. A
Partial or Rejected outcome from the edit loop itself has the reason `fault`, since the base
specification's Partial is a fault outcome.

### 3. What is written where

- `final.md` and `report.md` at the top of the project, as every run writes them.
- `articles/<run folder name>.md`, the same text, so that the next run does not replace it (PJ-8).
  The run folder's name is already unique (`Project.new_run_dir`).
- In the run folder: `record.jsonl` and **`persuasive-report.json`**, beside the edit loop's own
  `run.json`, `passes/`, `final.json` and `report.json`. The task asked for a `report.json` in the
  run folder, but the edit loop already writes one there (FD-5), which `shannon check` reads and
  checks, so the persuasive report's JSON has its own name. Folding the persuasive fields into the
  edit loop's `report.json` would change a file whose shape the base conformance checks rely on.
- Nothing is written to `project.toml`, `truths.md`, `benefits.md` or `personas/` (PJ-7).

A draft delivered as it stands has no edit loop record, so `shannon check` has nothing to check
in its folder; `replay` still rebuilds it from `record.jsonl`.

### 4. The report

`report.md` is this run's report followed by the edit loop's own (`runner.report.render_report`),
with its title dropped and its headings one level down, under "Editing and Final draft", so the
FD-5 content is kept as it is. The three facts of Section 8 (the pause was reached, gaps were
found, a verdict was *no*) are block-quoted at the top, and are also the first `run_end` notes.
"Convincing" is said only when the last draft verdict is *yes*, no verdict is missing, and the
final verdict, if asked, is *yes* (EN-6). Every other note (from `NegotiationResult.notes`,
`HandoverResult.notes`, `Components.persuasive_notes`, and the faults of the loop and the ending)
follows, in the report and in `run_end.notes`.

### 5. Reproducible draws

`run_start` records a `seed`; the run's random source is `random.Random(seed)`, and every draw
of a starting truth comes from it. The seed is drawn from the system when not given. It is not a
`shannon run` option: a test passes it to `run_persuasive`.

### 6. Attended and unattended

A run is attended exactly when an `ask_pause` callable is given; `run_start.attended` says which.
`shannon run --type persuasive` passes none unless `--attended` is given (PJ-4). With
`--attended`, the pause asks on standard input. The run's long work is in another thread, so the
question has to be read there: `Session` gained a `read_line` that `shannon run` sets to the
function it reads its answers with. An answer that is not *continue*, *wrap up* or *stop* is asked
again, up to three times; no answer (end of input) is *wrap up* (WL-10). In the harness the type
has no options, so `/run` is unattended; how the screen asks at the pause is a later task.

### 7. Progress

The pieces take no progress callback. The run's `RecordWriter` is a subclass that says one line
for the entries a person follows (each draw and round, each question with its ruling and the
counts so far, each segment, the pause, the verdicts, a fault), so nothing in the pieces had to
change. The lines name identifiers and counts and quote the Reader's questions, but never the
project's text or the article. The edit loop's pass lines come from its own progress events.

### 8. `--brief` and `--yes`

They are options of `shannon run`, not of a type, so `options_for` cannot refuse them. The run
function says they do not apply and goes on, as the task asked.

### 9. A copy of the state

`RunState.copy()` replaces `ending._trial`, which reached into the state's internals. The ending
uses it; the writing loop and negotiation had no such copy.

## Consequences

- `shannon types` lists `persuasive` without "not built yet", and `persuasive_pending.py` is gone.
- A run is reproducible from its record: the seed is there, and `replay` rebuilds the state.
- A person reading `report.md` sees the pause, the gaps and a *no* before anything else.
- The `/run` wiring of the attended pause in the harness, and its wording, are left for later.
