# 0032. A persuasive run in the harness, and `shannon record`

Status: accepted (2026-12-20)

## Context

`shannon run --type persuasive` made a whole run (ADR 0030), but in the interactive harness `/run`
under that type was always unattended: nobody could choose to continue, wrap up or stop at the
pause (WL-10, WL-11), and ADR 0030 left the question on the screen for later. The status line
knew only the states of an outlined run, and a finished run could be studied only by opening
`record.jsonl`. This record covers the three changes that fix those, and what the specification
and ADR 0030 left open.

## Decision

### 1. A run started from the screen is attended; the question is asked through the session

In the harness `/run` of the persuasive type is attended. The pause asks "N reader questions have
been accepted so far. Continue, wrap up or stop?" on the screen, through `Session`, and not on
standard input. `shannon run` is not changed: without `--attended` it asks nothing, with it the
question is read from standard input, in its own wording (ADR 0030).

The run is one long call in the session's work thread, and `run_persuasive` wants the answer as
the return value of `ask_pause(x)`. The outlined type asks for its outline's approval by ending its
work and starting new work when the answer comes, which a run in the middle of its writing cannot
do. So the session gained `ask_and_wait(prompt)`: the work thread shows the question with the
session's `ask` and waits. Three consequences follow.

- **The answer is taken while work is running.** `Session.handle` refuses input while work runs
  ("Still working"), except when the work is waiting on a question of this kind: then the line is
  the answer. A slash command at that moment does not answer; it shows the question again. The
  screen's wait loop reads a line while such a question is waiting and passes it to `handle`.
- **Ctrl-C at the question cancels the question, not the run.** The person who leaves it
  unanswered and cancels it gets *wrap up*, as an unattended run does (`pause` entry: actor
  `controller`, `choice` null, `attended` true). A second Ctrl-C, with no question waiting, stops
  the run as it does today. The alternative, one Ctrl-C ending everything, was refused because
  Ctrl-C is the only way to say "I do not want to answer" on a prompt.
- **An answer that is none of the three is asked again, up to three times**, then taken as no
  answer, as `pause_asker` does on standard input. Short forms (`c`, `w`, `s`) work.

A session without a thread of its own (`threaded=False`, which is what most tests use) has no one
to answer, since the work would run inside the call that has to read the answer. `ask_and_wait`
returns no answer at once, and the run is unattended. Tests of the pause use a threaded session
and answer with `handle`, as the screen does.

Whether a run is "in the harness" is `session.interactive` with no `read_line`: `shannon run`
passes `interactive=False` and a `read_line`, so it is never asked this way.

### 2. The status line names the states of Figure 2, from the same entries as the progress lines

The status line shows Setup, Thesis negotiation, Truth negotiation, Writing, Paused, Ending,
Revising, Editing and Final verdict (`persuasive/stages.py`). There is one source of truth: the
run's `RunState.phase`, read by the watched record (`_WatchedRecord`, the code that already says
the progress lines) each time an entry is written. The stage adds only what the state does not
know: after the hand-over the run is Editing, and from the Reader's request for the verdict on
the final text it is at the Final verdict. A stop is shown as Stopped. `run_persuasive` takes an
`on_stage` callback and the session shows the stage in place of its own state (`Session.stage`),
and clears it when the run ends; the status line then shows Delivered or Rejected, or Ready after
a cancel.

Because the stage is read when an entry is written, it can lag the state by one entry: the state
leaves Revising when the Reader's verdict is applied, which is after the entry that carries it.
This is invisible on a screen and tested against `replay` (the stage at each change is the replayed
phase after that entry).

### 3. `shannon record`

`shannon record [RUN] [--project DIR] [--json] [--kind KIND ...]` prints one line per entry: the
sequence number, the time (UTC), the kind, the actor and a summary. `RUN` is a folder name under
`.shannon/runs/`, a path to a run folder or to its `record.jsonl`; with none it is the newest run
folder, whatever its type. The summaries are short on purpose, and the command never prints the
full text of the project or of the article unless `--json` is given: a segment shows its part,
its word count and the truths it rests on, and a question, a reason or a thesis is cut off after
70 characters. `--json` prints the raw lines of the entries chosen. A run folder without a
`record.jsonl` (an outlined run, or an empty folder) gets a plain sentence and exit code 2, as
does a run that does not exist, a record that cannot be read and a `--kind` that is not a kind.
A record whose last line was cut short is printed, with a line saying so (RC-5).

It does not import `shannon check`'s code: that command is changing in parallel and reads the edit
loop's record, not this one.

### 4. The commands of the outlined type under another type

`/brief`, `/plan`, `/draft`, `/edit` and `/final`, and plain text (which starts the outlined
interview), say in one line that they belong to the outlined type and point to `/run` and
`/type outlined`, when the session's type is another one. `/final` and plain text are not in the
task description; they belong to the same flow and would otherwise start an outlined interview in
a persuasive project. When the type cannot be worked out (a broken `project.toml`) the command
does what it always did. `/report` shows `report.md`, which the last run of either type wrote.

## Consequences

- An outlined session is unchanged: its status line, its commands and its questions are as before.
- A run's pause has two askers, `pause_asker` (standard input) and `session_pause_asker` (the
  session); both give the same three answers to the run.
- Showing what is fixed before the run (persona, benefit, starting truth, length) and what is left
  to the Writer is done in the harness only; `shannon run` prints what it always did.
