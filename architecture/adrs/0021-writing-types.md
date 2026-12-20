# 0021. Writing types: how a run's type is chosen, and where it is recorded

Status: accepted (2026-12-20)

## Context

The companion specification, "The Persuasive Writing Flow" (`system-design/persuasive-writing/`),
adds writing types to the harness. A type decides which drafting flow turns a run's inputs into a
draft. A run has exactly one type, fixed before the first request to any model and recorded
(WT-1). The type `outlined` is what the program has always done and must stay exactly that (WT-3,
WT-6). A project may name a default type (PJ-5), and the harness should be able to list the types
(WT-7). The specification leaves open how a person chooses a type, where the code lives, and how
an `outlined` run records its type, since its record is the base specification's.

## Decision

### The package

`shannon_writer.writing_types` holds a `WritingType` (a name, a one-line description, what it
needs from a project, and a run function, plus three optional hooks for `shannon run`), a
`TypeRegistry` and the global `REGISTRY` with `register()`. The built-in types are listed as the
modules that define them (`BUILTIN_TYPES`); each module has a `WRITING_TYPE`, and the modules are
imported the first time the registry is used, so a type's code, and whatever it imports, loads
only when needed and cannot form an import cycle with the harness.

`outlined` (`writing_types/outlined.py`) wraps `Writing.run`, unchanged. Its run function calls
`session.writing.run()`, which goes on in the session (the approval question, then the run in the
session's long work) and sets the exit code itself.

### The run function

A run function gets a `RunContext`: the `Session` the run belongs to (which holds the project's
paths, the output and the cancel event), the type, and the options given for the type. The
settings are loaded on demand (`context.settings()`), with `--review` / `--no-review` applied,
because `outlined` loads its own and loading them first would change what it prints when they do
not load. The function returns the outcome, or `None` when the run goes on in the session; work
handed to `context.start_work` runs in the session's worker thread (so Ctrl-C is noticed) and the
outcome it returns is recorded as the exit code. A type that needs to ask the person something
uses `session.ask`, as `outlined` does for the outline's approval.

The context carries the Session rather than a bare set of paths because the harness and
`shannon run` both drive a Session, and a type that pauses for a person (the persuasive pause,
WL-10) has to ask through it.

### Choosing the type

In this order:

1. `shannon run --type NAME`, or `/type NAME` in the harness, which sets it for the session
   (`/type` alone shows it and where it came from);
2. otherwise the `type` key of `project.toml` at the top of the project folder, if that file
   exists and has the key;
3. otherwise `outlined`.

Only the `type` key of `project.toml` is read here; the rest of the file belongs to the project
corpus. A `project.toml` that does not parse, or whose `type` is not a non-empty string, is an
error rather than a silent `outlined`, because the person meant to choose a type. A name that is not a
registered type is an error that lists the types. Names are matched without regard to case.

The type is fixed when `shannon run` starts, before the session is built, and when `/run` is
typed in the harness, before the type's run function is called: in both cases before any
request to a model (WT-1). `shannon run` pins it in the session, so `project.toml` is read once.
A `/type` typed while an `outlined` run waits for its approval does not change that run; it
applies from the next `/run`.

### What `shannon run` does with a type

`shannon run` chooses the type first. Each type may add options of its own through an
`OptionAdder` (`add_options`); they appear in `--help` under "options for --type NAME" and reach
the run function as `context.options`, keyed by their `dest`. Giving an option of a type other
than the run's is an error. The two other hooks are `outlined`'s pieces of the old command:
`check_inputs` (the brief file must exist, with the old message) and `input_lines` (the
"Brief:" line). A type without them gets neither. A line "Writing type: NAME (chosen with
--type)" or "(from project.toml)" is printed only when the type was not the default, so the
output of `shannon run` with no type and no `project.toml` is exactly what it was.

### Recording the type

An `outlined` run records its type as a `type` field of `run.json`, written by the Controller:
`"type": "outlined"`, directly after `format`. The value is the Controller's `writing_type`
attribute, which defaults to `outlined`; another type that runs the Controller for its edit loop
can set it on its own Controller. `RunRecord.writing_type` reads it, and a record with no such
field (every record written before this change, such as `tests/fixtures/reorder-margin-run`)
reads as `outlined`. The record format number is unchanged: the field is an addition, every old
record still loads, and `shannon check` still passes on it. The conformance checks do not look
at the field.

### One list of type names

The registry is the only list of writing type names. `shannon project check --type NAME`
(`projects.check.check_complete`) looks the name up in it, so an unknown name there is the same
error, listing the same types; `projects.check.CHECKS` holds only the completeness check of each
type that has one, and a registered type with no entry needs nothing from a project.

So that `persuasive` is on that list before its flow exists, it is registered now by
`writing_types/persuasive_pending.py`. `shannon types` lists it as not built yet, and running it
says so and makes no run (exit code 2), before any request to a model, as a command listed
before its code exists does. The module that builds the flow takes its place in `BUILTIN_TYPES`.
(It has since: `persuasive/run.py` registers the type and the placeholder is gone; ADR 0030.)

### The same words for a bad project.toml

`project_default_type` reads only the `type` key; `projects.loader` reads the whole file. Both
refuse rather than fall back when the file is not valid TOML or `type` is not a non-empty
string, and both use the same words for it (`NOT_VALID_TOML` and `TYPE_NOT_A_STRING` in
`writing_types.choice`): "project.toml: is not valid TOML: ..." and "project.toml: type must be a
non-empty string".

## Consequences

- An `outlined` run behaves, writes its files and keeps its record as before, apart from the one
  field. The existing tests pass, apart from two that list the commands, which gained `types`
  and `/type`, and one in `tests/test_projects.py` whose unknown-type message now comes from the
  registry.
- A second type is added by writing its module, giving it a `WRITING_TYPE`, and listing it in
  `BUILTIN_TYPES` (or calling `register`). Nothing in `outlined` changes.
- `/plan`, `/draft`, `/edit`, `/final`, `/brief` and plain text at the prompt are still the
  `outlined` steps, whatever the session's type. A type that needs its own step commands will
  have to say what those do under it.
