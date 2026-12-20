# Projects: the corpus a persuasive run writes from

A **project** is a corpus prepared in advance: **truths** (statements you vouch for), **benefits**
a reader might want, and **personas**, each with a **soul document** that describes one kind of
reader. The point of preparing it first is that a run then needs nobody present. The specification
is ["The Persuasive Writing Flow"](../system-design/persuasive-writing/persuasive-writing-flow-design-spec.pdf)
(Definition 1 and requirements PJ-1 to PJ-8 and IN-1 to IN-4).

A project is the project folder the harness already has: the folder you start `shannon` in, or
the one `shannon run --project DIR` names. The corpus is a few files at the top of it.

This page covers the files, the three commands that check and show them, and the rules a run
follows. What to put in them (a good soul document, truth and benefit) is in
[`persuasive-writing.md`](persuasive-writing.md#preparing-a-project-that-works). To have an agent
build a project from your notes, give it [`preparing-a-project.md`](preparing-a-project.md). Nothing on this page calls a model. To write an article from a project, run
`shannon run --type persuasive --project DIR` ([`harness.md`](harness.md#a-persuasive-run)).

## The files

```
my-project/
  project.toml        the name, optionally the default type, defaults and settings
  truths.md           the truths
  benefits.md         the benefits
  personas/
    commuter.md       one soul document per persona
    shopper.md
  brief.toml          (the brief of the piece, as before)
  final.md  report.md (what a run writes: not part of the corpus)
  articles/           (a copy of each persuasive run's article: not part of the corpus)
  .shannon/           (what a run writes: not part of the corpus)
```

`shannon project init` writes starter versions of these with one commented example of each kind.

A complete project to read or copy is
[`examples/persuasive-cast-iron`](../examples/persuasive-cast-iron/README.md): a made-up seller of
cast-iron pans, with 25 truths, 3 benefits (one of which the truths cannot support, on purpose)
and 2 personas. The specification's worked example (its Section 9.2) can be followed in it.

### `project.toml`

```toml
name = "Kettle shop"            # shown in reports; defaults to the folder name
type = "persuasive"             # the default writing type; leave it out for "outlined"

[defaults]                      # all optional: a choice you fix for every run
persona = "commuter"            # the identifier of a persona
benefit = "B1"                  # the identifier of a benefit
starting_truth = "T2"           # the identifier of a truth
length = 6                      # requested length in body segments; at least 1

[persuasive]                    # optional: overrides the persuasive settings for this project
max_starts = 2                  # any persuasive.* setting, by its name (docs/settings.md)
```

A choice you leave out of `[defaults]` is made by the Writer, who gives its reason. A value given
when a run is started overrides the project's default (PJ-5). The `[persuasive]` table is kept as
written and handed to the run, which checks its keys against the persuasive settings.

### `truths.md` and `benefits.md`

A Markdown list. Each top-level item is one truth or benefit, written `- T1: the statement` (or
`- B1: ...`). An indented line under a truth that starts `Source:` gives its source. A statement
may carry on over indented lines.

```markdown
Notes for me: the claims below are the ones I have tested myself. This is ignored.

- T1: The kettle boils a litre of water in under three minutes.
  Source: the shop's own test, March 2026
- T2: The lid is held on by a hinge,
  so it cannot be lost.
- T3: The cord is one metre long.
  Source: the box
```

```markdown
- B1: A hot drink without the wait.
- B2: One less thing to replace.
```

Anything before the first list item, and any line that is not part of an item, is a note to
yourself and is ignored. So are `<!-- comments -->` and anything inside a fenced code block.
Notes never change the project's version.

Every item needs an **identifier**: letters, digits and hyphens, and different from every other
item in the same file. An item with no identifier, or a repeated one, is a problem and the message
names the file and the line.

### `personas/<id>.md`

One file per persona. The file name without `.md` is the persona's identifier, the first `#`
heading is its name, and the **whole file** is its soul document. The program requires no structure
inside it (IN-3). It helps to say who the reader is, what they already believe, what they need,
when they doubt a claim, and what settles the doubt:

```markdown
# Early-morning commuter

Priya leaves home before six and drinks tea at her desk. She already believes that small
appliances are over-priced and that "fast" on a box means little. She needs her tea before her
first meeting. She doubts any claim with no number in it, and a number from a test she could
repeat settles it.
```

Only `.md` files directly in `personas/` count. A file with another ending, such as the starter's
`example-reader.md.example`, is ignored until you rename it.

## Checking a project

```bash
shannon project check                       # this folder
shannon project check --project ~/kettle    # another folder
shannon project check --type persuasive --min-truths 5
```

`check` prints one line per problem, each beginning with the file it is about, and exits **0** when
the project is complete for the type and **2** when it is not. With no `--type` it uses the type in
`project.toml`, or `persuasive` if there is none. On an empty folder:

```
truths.md: 0 truths found, and a persuasive run needs at least 3 (the file is missing)
benefits.md: no benefit found, and a persuasive run needs at least 1 (the file is missing)
personas/: no persona found, and a persuasive run needs at least 1 (one file per persona, such as personas/analyst.md)

The project 'my-project' is not complete for the type persuasive: 3 problems. Fix them, or run 'shannon project init' to start from example files.
```

After `shannon project init`, the same three problems are printed without "(the file is missing)",
since the starter files exist and hold only a commented example. A complete project prints
`The project 'NAME' (version ...) is complete for the type persuasive.` and exits 0.

What makes a project complete for **`persuasive`**:

- at least 3 truths (the specification's *n<sub>min</sub>*; `--min-truths` changes the number),
- at least 1 benefit,
- at least 1 persona, and every persona's soul document is not empty,
- every `[defaults]` choice names an item that exists, and `length` is at least 1,
- no problem in the files themselves: a bad identifier, a repeated one, an item with no statement,
  a persona file with no `# Name` heading, a file that is not UTF-8, TOML that does not parse, a
  value of the wrong kind, or an unknown key in `[defaults]`.

The `outlined` type needs no project, so every project is complete for it. The names `--type` takes are the writing types `shannon types` lists; a name that is not one is an error that lists them, and a type with no completeness check of its own needs nothing from a project.

## Looking at a project

`shannon project show` prints the name, the **version**, the folder, the type, the defaults, the
counts and every item, then any problem found in the files. In the harness, `/project` shows the
same.

The **version** is the first 12 hex characters of a SHA-256 over the content in a fixed order:
the name, the type, the defaults, the `[persuasive]` table, and every truth (identifier,
statement, source), benefit and persona (identifier, name, soul document). It changes when any of
those changes, and does not change when only notes, comments or blank space change. A run records
it.

## What a run does with a project

- **It reads a snapshot.** A run loads the project once (`shannon_writer.projects.load_project`)
  and uses that, so editing a file while a run is going does not affect the run (PJ-6). The loaded
  `ProjectContent` cannot be changed, and `to_dict()` gives the whole of it, version included, for
  the run's record.
- **It never changes the corpus** (PJ-7). What a run learns about the project, such as a gap, goes
  in its report. Only `shannon project init` ever writes a corpus file, and it never overwrites
  one.
- **The files a run writes are not the corpus.** `final.md`, `report.md`, `articles/` and
  `.shannon/` sit in the same folder but are outputs, so writing them does not change the project
  or its version. Each persuasive run keeps its own copy of its article as
  `articles/<run folder name>.md`, so the next run does not replace it.
- **The limits come from three places** (PJ-5): a value given when the run is started
  (`--length`), then the project's (`[defaults] length`, then the `[persuasive]` table), then the
  settings. A `[persuasive]` key that is not a persuasive setting, or a value out of range, stops
  the run before it starts, with a message naming it.
- **Any number of runs may use a project**, one after another or at the same time (PJ-8): they
  only read it.

## From Python

```python
from shannon_writer.projects import check_complete, load_project

content = load_project("my-project")        # raises NotADirectoryError if there is no folder
print(content.version, len(content.truths))
problems = check_complete(content, "persuasive", min_truths=3)   # [] when complete
record_entry = content.to_dict()            # plain JSON values
```

`load_project` does not stop at the first mistake: `content.problems` holds every one found while
reading, and `check_complete` includes them in its lines. The decision record is
[ADR 0020](../architecture/adrs/0020-project-corpus.md).
