# 0002. The harness screen, the Session and the project folder

Status: accepted (2026-12-06)

## Context

Typing `shannon` should feel like a coding harness built around writing: a banner, a prompt
with history and completion, slash commands and a status line. Later work must be able to run
the same steps without a terminal (`shannon run`, tests), and several agents will attach
behaviour to commands in parallel. The specification defines the states of a run (Figure 3) but
says nothing about a screen or about files on disk.

## Decision

- **Session and screen are separate.** `shannon_writer.tui.session.Session` holds the project,
  the model names, the run state and the command registry. Its one entry point is
  `handle(line)`. It never prints: it writes to an `Output` (text, streamed text, tables, a
  progress line that updates in place, clear). `RichOutput` draws in the terminal;
  `RecordingOutput` keeps events for tests. `tui.app.Harness` is the only code that touches
  prompt_toolkit.
- **One command registry.** Every slash command is registered once with a one-line description.
  A command without a handler answers "Not built yet."; later work calls
  `registry.attach(name, handler)`. Plain text goes to one replaceable `text_handler`.
- **A "Ready" state before a run.** The status line shows `Ready` until a run starts, then the
  states of Figure 3 by their names. Ready is a state of the session, not of a run, so Figure 3
  is unchanged.
- **Model names come from the Session.** The status line reads `Session.models`; until the
  settings code supplies them each name shows "not set".
- **Project folder.** The folder `shannon` starts in is the project. `brief.toml`, `final.md` and
  `report.md` sit in it; everything else goes under `.shannon/`, with each run in
  `.shannon/runs/<YYYY-MM-DD_HH-MM-SS>/` (a `-2`, `-3` suffix if two start in the same second).
  `.shannon/` is created only when something is written, so opening and closing the harness
  leaves the folder untouched.
- **Ctrl-C.** Clears a line that has text, cancels a running command (the Session's
  `cancel_requested` event is set for work running in other threads), and exits when pressed twice
  on an empty prompt. Ctrl-D and `/quit` also exit.
- **Not a terminal.** If stdin or stdout is not a terminal, bare `shannon` prints `--help` and
  exits with code 0.

## Reasons

- Keeping the logic out of the screen lets tests and the non-interactive `shannon run` drive
  exactly what the user drives.
- A single registry keeps `/help`, completion and dispatch in step, and lets each later task
  change one handler without touching the screen.
- Run folders named by date and time sort in order and need no counter file.

## Consequences

- Handlers for long work should check `session.cancel_requested` so Ctrl-C stops worker threads,
  and should report progress through `session.output.progress` rather than printing.
- `shannon run` can build a `Session` with a `RecordingOutput` (or its own `Output`) and call the
  same handlers.
