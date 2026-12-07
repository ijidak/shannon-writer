# Architecture

How the `shannon` program is laid out. The behaviour is defined by the specification,
`system-design/shannon-ghostwriter-design-spec.pdf`; this page only says where each part lives.
Keep it current whenever a package gains a module.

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
| `shannon_writer.config` | Reading and writing settings (TOML) |
| `shannon_writer.tui` | The interactive terminal screen (prompt_toolkit and rich) |
| `shannon_writer.cli` | The `shannon` entry point and its commands: (none), `setup`, `doctor`, `config`, `run`, `check` |

## Rules of the split

- Generating and judging components are models, and their output is not trusted: the Controller
  checks every output against a range or an invariant before using it.
- Only the Restructurer changes the structure of the work. A model proposes text and gives
  opinions; it never edits the structure directly (specification, GL-2).
- `core` does not import from `modes`, `models` or `tui`. `modes` use `core` and `models`.
  `tui` and `cli` sit on top.

## The interactive harness (`shannon_writer.tui`)

Typing `shannon` with no command opens the harness in the current folder (see ADR 0003).

| Module | Holds |
|---|---|
| `tui.session` | `Session`: the project, the model names for the status line, the run state, the command registry and the handler for plain text. `Session.handle(line)` is the only entry point. Also `RunState` (Ready plus the states of the specification's Figure 3) and `ModelNames` |
| `tui.commands` | `CommandRegistry` and the built-in slash commands with their one-line descriptions. A command with no handler answers "Not built yet."; later work calls `registry.attach(name, handler)` |
| `tui.builtins` | Handlers that exist so far: `/help`, `/status`, `/clear`, `/quit` |
| `tui.output` | The `Output` protocol the Session writes to (text, streamed text, tables, an in-place progress line, clear), `RichOutput` for the terminal and `RecordingOutput` for tests and non-interactive runs |
| `tui.project` | `Project`: `brief.toml`, `final.md`, `report.md` in the folder; everything else under `.shannon/`, each run in `.shannon/runs/<date>_<time>/` |
| `tui.app` | `Harness`: the prompt_toolkit loop (history, paste, slash completion, status line, Ctrl-C) around a Session; `start()` is what `cli` calls |

The screen never decides anything: it reads a line, calls `Session.handle`, and the Session
writes to its `Output`. Tests drive a `Session` directly, and drive `Harness` with keystrokes
through a prompt_toolkit pipe input.

## Status

Built: the package layout, the `shannon` command surface, the interactive harness screen with
its command registry (`/help`, `/status`, `/clear`, `/quit` work; the other commands and the
plain-text handler are stubs), tests and CI. The subcommands still print "Not built yet." and
exit with code 2.

## Decisions

See `architecture/adrs/`. 0001 records the Python stack. 0003 records how the harness screen is
split from the Session and where a project keeps its files.
