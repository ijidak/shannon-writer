# 0020. The project corpus: files, loading and completeness

Status: accepted (2026-12-20)

## Context

The persuasive writing flow specification (`system-design/persuasive-writing/`) says a run reads
a **Project**: a corpus of truths, benefits and personas prepared in advance (Definition 1,
PJ-1 to PJ-8, IN-1 to IN-4, Table 5). It says what a project holds and how a run must treat it,
not what the files look like. The program already has a project folder (ADR 0003). Something has
to say which files make up the corpus, how they are read and checked, and how that squares with
PJ-7 ("a run must not change the project") when a run writes `final.md`, `report.md` and
`.shannon/` into the same folder.

## Decision

- **The program's project folder is the specification's Project.** There is no second kind of
  project and no registry of them. The folder `shannon` starts in, or the one `--project` names,
  holds the corpus. `tui.project.Project` (the paths) is unchanged.
- **The corpus is four kinds of file at the top of the folder:**
  - `project.toml`: `name`; optional `type`; optional `[defaults]` (`persona`, `benefit`,
    `starting_truth`, `length`); optional `[persuasive]` (kept as written, for the run to check).
  - `truths.md` and `benefits.md`: Markdown lists, `- T1: the statement`, with an indented
    `Source:` line for a truth. Anything before the first item, between items or in an HTML
    comment is a note and is ignored.
  - `personas/<id>.md`: one per persona; the file name is the identifier, the first `#` heading
    the name, the whole file the soul document, with no required structure (IN-3).
  Markdown and TOML were chosen because the author edits them by hand and reads them in a diff.
- **Identifiers** are letters, digits and hyphens and unique within their set. A missing,
  invalid or repeated one is a problem naming the file and line; the item is left out.
- **Loading** (`projects.load_project`) returns a frozen `ProjectContent` and reports every
  problem it finds in `problems` instead of stopping at the first. A project with no
  `project.toml` takes the folder's name. The `version` is the first 12 hex characters of a
  SHA-256 over the content as canonical JSON (name, type, defaults, `[persuasive]`, truths in file
  order, benefits in file order, personas by identifier). Notes, comments, blank space and
  problems are not content and do not change it.
- **Completeness** (`projects.check_complete(content, type, min_truths=3)`) returns one plain line
  per problem (PJ-3). `persuasive` needs at least `min_truths` truths, a benefit, a persona, every
  soul document non-empty, every default naming an item that exists, and `length` of at least 1.
  `outlined` needs nothing (WT-3).
- **A persona with an empty soul document is a problem even when another persona is fine.** The
  task statement asks only for "at least one persona whose soul document is not empty", but
  Table 5 says a persona is valid only when its soul document is non-empty, and the Writer may
  choose any persona when none is fixed (IN-4), so one empty persona would be a possible choice
  with nothing in it. The specification is the stricter and is followed.
- **PJ-7 and the files a run writes.** The corpus is the files above. `final.md`,
  `report.md` and everything under `.shannon/` are outputs of runs, not part of the Project, so
  writing them does not change it, and none of them is read by `load_project` or counted in the
  version. Nothing in `shannon_writer.projects` writes to a corpus file, except
  `shannon project init`, which creates starter files and never overwrites one. A run loads the
  project once and uses that snapshot (PJ-6).
- **Commands:** `shannon project check` (exit 0 complete, 2 not), `show` and `init`, and the
  harness's `/project`, which shows the same as `show`. Without `--type`, `check` uses the type in
  `project.toml` and otherwise `persuasive`: a project is a corpus, and checking an empty folder
  against `outlined`, which needs none, would always pass.
- **`[persuasive]` is not validated here.** The names of the persuasive settings belong to the
  settings work; this table is stored and passed on as TOML.

## Consequences

- Later work (the type registry, the persuasive Controller) calls `load_project` once per run and
  puts `to_dict()` in the run record.
- `projects.check.CHECKS` holds the completeness check for each type this package knows
  (`outlined`, `persuasive`). A type registry added elsewhere should route to it or replace it.
- A statement that begins with a word and a colon, such as "Note: the lid", reads as an
  identifier. The cost of the plain list form is accepted.
