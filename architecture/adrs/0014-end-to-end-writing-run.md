# 0014. The end-to-end run: the harness, `shannon run` and the report

Status: accepted (2026-12-07)

## Context

Every part of the specification existed on its own: the interview and the Planner (ADR 0009),
the Drafter, Stitcher and Humanizer (ADR 0013), the measure stage (ADR 0010), the Restructurer
(ADR 0008), the Controller (ADR 0012), the model clients (ADRs 0005, 0006), the settings (ADR
0004) and the harness screen with its Session (ADR 0003). Nothing joined them, so a person could
not yet type `shannon`, describe a piece and get a text.

Joining them raised questions the specification does not answer, because they are about the
program and not about the method: how a Session that never blocks asks the user a question, how
a run of several minutes keeps the screen responsive, how the Controller's single run (Algorithm
1) is offered as separate `/draft`, `/edit` and `/final` commands, where a run keeps its files,
and what the report for a person holds.

## Decision

1. **A new package, `shannon_writer.runner`, builds the components and writes the report.** It
   sits above `core`, `models`, `modes` and `config` and below `tui` and `cli`, and it never
   prints. `build_components(settings, cache_path)` builds one Writer per configured writing
   model, the scoring model through `build_scoring_model` with its answer cache at
   `cache_path`, and `core.Parameters` from the settings' `parameters` section, then the
   Planner, Drafter, Measurer and Finalizer, each on the writer its `roles` setting names.
   `Components.controller()` wires the Controller as ADR 0012 asks: `scoring_retries=0`
   (`ModelMeasurer` already retries each request), a Planner built with `r_max = 0` (the
   Controller drives the re-plans), `outline_check=check_outline`, and a `usage=` callable.
   `Components.assemble` does the same wiring over given clients, so the tests use the fake
   clients with exactly the wiring of a real run.
2. **Requests and tokens are counted by a wrapper, not by the components.** Every Writer is
   wrapped in a `TrackedWriter` that counts calls and the tokens the provider reported; the
   scoring model reports its own usage. `Components.usage_counts()` puts them in
   `Report.counts` under names such as `primary_writer_requests`, `primary_writer_input_tokens`,
   `scorer_requests` and `scorer_cache_hits`, so `report.json` carries them, and `report.md`
   shows them as one row per model.
3. **A failure is explained from what the model client raised.** The `TrackedWriter` keeps the
   last error of each kind (not a reply that was merely invalid JSON, which is asked for
   again). When a step fails, or a run ends as Partial or Rejected, the Session prints one
   sentence per kind of failure with what to do next, such as "The scoring model rejected the
   key. Run `shannon doctor`.". A missing key is found before any request, as a `SetupProblem`
   naming the environment variable. No message carries a key.
4. **The Session asks questions without blocking.** `Session.ask(prompt, on_answer)` writes the
   question to the Output and remembers it. The next line given to `Session.handle` that is not
   a slash command goes to `on_answer` instead of the text handler; an empty line counts as an
   answer (it skips a question of the interview). A slash command still runs while a question
   waits, and the question is shown again afterwards. So the interview and the approval need no
   terminal: a test answers by calling `handle` again, and `shannon run` answers from standard
   input. The screen shows `?` instead of `>` while a question waits.
5. **Long work runs off the input thread.** `Session.start_work(fn)` runs `fn` in a daemon
   thread when the Session is `threaded` (the screen and `shannon run`), and at once in the
   caller's thread otherwise (tests). While it runs the screen does not read input; it waits in
   short steps so that Ctrl-C reaches it, and Ctrl-C sets `cancel_requested`, which the
   Controller checks between steps (`should_cancel`). The run's record is completed either way.
   Input given while work runs is refused with a line saying so. An exception that escapes the
   work is reported as one line, not lost with the thread.
6. **Plain text starts the interview; the plan has two confirmations.** The description the
   user typed goes into the source material under a label. The seven questions are asked one at
   a time (question 7 once per heading), each skippable with Enter, then one chance to paste
   source material. `Planner.complete_brief` runs first and the derived answers are shown with
   "Use these answers? (yes / edit)", as ADR 0009 intended; then the outline is shown as a
   table and the Session asks "Approve this outline? (yes / edit / re-plan)". `edit` opens
   `brief.toml` in `$VISUAL` or `$EDITOR` and plans again from the saved file; `re-plan` asks
   for another outline with one line of feedback. Nothing is drafted before the answer is yes.
   The planning before approval uses the Planner with the real `r_max`; the Controller is then
   given the approved plan (`plan=`), so it does not plan again.
7. **`brief.toml` is the brief.** The Session reads it before every command and, when it has
   changed, drops the outline, the draft and the approval, since they were made from the old
   brief. The completed brief is written back to it, with derived answers marked. Text typed
   at the prompt when the folder already has a brief does not start a second interview; it
   says to use `/run`, `/brief` or `/new`. `/new` moves the brief to
   `.shannon/briefs/<date>_<time>-brief.toml` and never deletes it.
8. **`/run` is one Controller run; `/edit` and `/final` split it by repeating it.** The
   Controller owns the loop and the record, and it finalizes as part of the run. `/edit` runs
   it with a finalizer that puts the final draft off (`DeferredFinal`: the edited structure
   written out, with a note), over a Measurer and Drafter that remember their answers, into
   `<run folder>/edit-loop/`. `/final` runs the piece again with the real Finalizer over those
   remembered answers, into the run folder: the loop takes the same path at no cost and only
   the final draft is new, and the result is one complete, ordinary run record. `/draft` is
   the Drafter and the Segmenter's check, with up to `r_max` more tries, as the Controller
   does it; the draft is then given to the Controller (`draft=`). The alternative, teaching the
   Controller to stop after the loop and resume, would have put harness concerns into
   Algorithm 1.
9. **One run folder per piece.** `.shannon/runs/<date>_<time>/` is created when the components
   are first built, and holds the scoring cache (`scoring-cache.jsonl`), `draft.md` when
   `/draft` wrote one, `edit-loop/`, and the Controller's record. A second full run of the same
   piece gets a fresh folder, because the Controller refuses a folder that holds a record. A
   folder still empty when the piece is abandoned is removed.
10. **What is shown during a run.** The Drafter's text is streamed through `Output.open_stream`
    (pushed piece by piece from its `on_text` callback). Each pass prints the Controller's own
    line (`describe_pass`): pass number, mean disjointedness, signal smoothness, noise sentences
    and the operations applied. After the loop a chart of text bars shows the signal of each
    paragraph in the first measurement and in the last, with the signal band and the paragraphs
    outside it (the specification's Figure 4). Then `final.md` and `report.md` are written and
    the outcome is printed with one sentence saying what it means.
11. **`report.md` is rendered from the run's result.** It holds the outcome and its meaning, the
    Controller's notes, the final scores of the edited work and of the final text, the key
    points no signal sentence conveys, the paragraphs outside the signal and disjointedness
    bands with their first words, a table of what each pass did, the chart, and the requests and
    tokens of each model. It is a pure function of the result, so it repeats exactly.
    `report.json` in the run folder stays the record for programs (FD-5).
12. **`shannon run` is the same Session with a plain Output.** `--brief FILE` (default
    `brief.toml` in the project folder), `--project DIR` and `--yes`. Without `--yes` the
    answers to the two questions are read from standard input, and an empty input means
    nothing is drafted. Exit code 0 for Converged or Bounded, 1 for Partial, 2 for Rejected or
    when no run was made. Ctrl-C asks the run to stop between steps; a second Ctrl-C quits.
13. **A stopped run leaves the piece where it was.** When the user cancels, the Controller
    delivers what it can (Partial once something was measured, otherwise Rejected) and the
    record is kept. The Session keeps the approved outline, so `/run` writes the piece again
    into a fresh run folder.

## Not done here

- **Review by the second writer.** The settings have `review.enabled`, `review.stages` and
  `review.rounds`, and `roles.reviewer`, but no reviewing component exists and the
  specification does not define one. When `review.enabled` is true a run says that the setting
  has no effect. The second writer is used for any job the `roles` section gives it.
- **Resuming a run from its record** after the program has exited. The record is complete and
  `RunRecord.load` reads it, but the Session starts a piece from `brief.toml`.

## Consequences

- The harness and `shannon run` cannot drift apart: both are a Session and `/run`.
- `/edit` then `/final` measures the edit loop once and the final text once, the same number
  of scoring requests as `/run`. It keeps two records (`edit-loop/` and the run folder).
- The scoring cache belongs to one run folder, so a second piece, or a second full run of the
  same piece, asks the scoring model again.
- A Session in threaded mode writes to its Output from the worker thread. The screen does not
  read input meanwhile, so the two never write at once.
- The first live run (Anthropic's default writing model, Cerebras's default scoring model, a
  made-up 250-word piece) ran every stage but ended as Partial: the Planner wrote an opening key
  point that joins two facts, the Drafter spread it over two sentences, and the Utility Scorer,
  which judges one sentence at a time, credited neither. The Controller spent both redrafts on
  it and stopped before the Restructurer ever ran, so the noise sentences stayed and the
  final check failed. That is behaviour of the Planner, the Measurer and the Controller as
  specified, not of this wiring, and is left to follow-up work: asking the Planner for key
  points that one sentence can state, or judging coverage over a paragraph.
