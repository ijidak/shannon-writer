# Using the harness

Type `shannon` in the folder that holds (or will hold) your piece. That folder is the writing project. You get a banner, a prompt and a status line at the bottom showing the project, the writing models, the scoring model and the state of the run (`Ready` before anything starts, then the specification's Planning, Drafting, Measuring, Reshuffling, Finalizing, Delivered or Rejected). The model names come from the settings.

Type what you want written in plain words, or a slash command. Plain text starts the planner's interview for a new piece (the [Quick start](../README.md#quick-start) walks through it); if the folder already has a `brief.toml`, use `/run` instead. Tab completes commands, the up arrow recalls earlier input, and pasting several lines sends them as one input. When the harness has asked you something, the prompt changes from `>` to `?` and your next line is the answer (an empty line too); a slash command still works and the question waits.

| Command | What it does |
|---|---|
| `/help` | List the commands |
| `/new` | Start a new piece in this project. The brief of the piece before moves to `.shannon/briefs/` |
| `/brief` | Show the brief (brief.toml) and where each answer came from. `/brief edit` opens it in your editor |
| `/plan` | Build the outline from the brief, show it, and ask "Approve this outline? (yes / edit / re-plan)" |
| `/draft` | Write the initial draft from the approved outline, shown as it is written |
| `/edit` | Measure and reshuffle the draft until it is stable: one line per pass, then the chart |
| `/final` | Stitch and humanize the edited work into final.md, and write report.md |
| `/run` | Do everything that is left: plan, draft, edit and finalize, stopping only for the outline's approval. Under a writing type other than `outlined`, it runs that type instead |
| `/type` | Show the writing type of the next run and where it comes from. `/type NAME` chooses one for this session |
| `/status` | Show the project, the models, the writing type, the state of the run and where the piece is |
| `/report` | Show the report of the last run (report.md) |
| `/project` | Show the project's truths, benefits and personas (the same as `shannon project show`; see [projects.md](projects.md)) |
| `/config` | Show the settings and where each one came from |
| `/model` | Show or change the writing and scoring models |
| `/clear` | Clear the screen |
| `/quit` | Leave the harness |

`/plan`, `/draft`, `/edit` and `/final` run one mode each, in that order, so you can stop and look after each; `/run` does whatever is left. Each needs the step before it and says so if it is missing ("There is no outline yet. Type /plan first, or /run to do everything."). If you change `brief.toml` (with `/brief edit`, by answering `edit` at the approval, or in another window), the outline and the draft made from the old brief are dropped and planning starts again.

Every run has a writing type, fixed when `/run` is typed and before any model is asked. `/type NAME` sets it for the session; otherwise it is the `type` key of `project.toml` in the project folder, if there is one, and otherwise `outlined`, which is the run this page describes. `/status` shows it. `/type` while a run waits for the outline's approval does not change that run; it applies from the next `/run`. See [Writing types](#writing-types) below.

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

## Writing without the screen: `shannon run`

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
| `--brief FILE` | The brief to write from (default: `brief.toml` in the project folder). [The brief](brief.md) shows the format. Answers the planner works out are written back to it, marked derived |
| `--project DIR` | The project folder, where `final.md`, `report.md` and `.shannon/` go (default: the current folder) |
| `-y`, `--yes` | Approve the outline, and the answers the planner worked out, without asking |
| `--review`, `--no-review` | Turn [review by the second writer](review.md) on or off for this run, whatever `review.enabled` says |
| `--type NAME` | The writing type (default: the `type` key of `project.toml` in the project folder, else `outlined`). See [Writing types](#writing-types) |

Without `--yes` it shows the outline and reads the answer to "Approve this outline? (yes / edit / re-plan)" from standard input. If there is no answer (the input is empty), nothing is drafted.

| Exit code | Meaning |
|---|---|
| 0 | The run ended as Converged or Bounded |
| 1 | The run ended as Partial |
| 2 | The run ended as Rejected, or no run was made: an unknown writing type, no brief, settings that do not load, a missing key, or an outline that was not approved |

Ctrl-C stops the run after its current step and keeps the record; Ctrl-C a second time quits at once.

## Writing types

A writing type decides how a run's draft comes to exist. A run has exactly one, chosen before anything else happens, and its record names it. `shannon types` lists the types, each with what it does and what it needs:

```
$ shannon types
Writing types:
  outlined    Plan an outline from a brief, draft it in one request, then edit and finalize it (the default).
              Needs no project corpus: a brief (brief.toml, or the interview in the harness).
  persuasive  A Writer and a simulated Reader agree on a thesis, then the Writer answers the Reader's questions one segment at a time (not built yet).
              Needs a project: truths.md (at least 3 truths), benefits.md (at least 1 benefit) and personas/<id>.md (at least 1 persona with a soul document).

Choose one with `shannon run --type NAME`, `/type NAME` in the harness, or type = "NAME" in project.toml. Without one, a run is outlined.
```

The type is chosen in this order:

1. `shannon run --type NAME`, or `/type NAME` in the harness (for the rest of the session);
2. otherwise the `type` key of `project.toml` at the top of the project folder, if the file exists and has the key (only that key is read here);
3. otherwise `outlined`.

`persuasive` is listed but its flow is not built yet: a run of it says so and exits 2, before any model is asked. A name that is not a type, a `project.toml` that is not valid TOML, or a `type` that is not a non-empty string is an error, and nothing is run; the message lists the types, and is worded as `shannon project check` words the same problem. A type may have options of its own for `shannon run`; `shannon run --help` lists them under "options for --type NAME", and giving one to a run of another type is an error.

`outlined` is the run the rest of this page describes. When a type is given or comes from `project.toml`, `shannon run` first prints a line such as `Writing type: outlined (chosen with --type)`; with neither, its output is as it always was. An outlined run's `run.json` records `"type": "outlined"`; a record written before types existed has no `type` and reads as outlined. ADR 0021 records these choices.
