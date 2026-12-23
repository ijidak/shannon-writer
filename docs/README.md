# Documentation

For illustrated overviews, open [the visual guide](index.html) in a local browser. Search by
topic or command, or use the links at the foot of each guide to read in order. The Markdown
pages below give the full details.

The [top-level README](../README.md) is the user guide: what the program does, how to install it,
set it up and use it, what leaves your machine, and what to do when something goes wrong. These
pages hold the detail behind it, and the material for people who work on the code.

## Using the program

| Page | What it covers |
|---|---|
| [`settings.md`](settings.md) | Every setting and its environment variable, where settings come from, API keys, and the `shannon config` commands |
| [`setup-and-doctor.md`](setup-and-doctor.md) | `shannon setup` and `shannon doctor` in full: the questions, every flag, scripted setup, the failures `doctor` names |
| [`harness.md`](harness.md) | The interactive harness and `shannon run` in full: the slash commands, the files a project holds, flags and exit codes |
| [`brief.md`](brief.md) | The format of `brief.toml` |
| [`projects.md`](projects.md) | Projects: the files of truths, benefits and personas a persuasive run writes from, and `shannon project check`, `show` and `init` |
| [`preparing-a-project.md`](preparing-a-project.md) | Instructions to hand to an agent, with your notes, so that it builds a project for you: the questions a project answers, the rules for working from notes, the formats, the steps and the report |
| [`persuasive-writing.md`](persuasive-writing.md) | The persuasive type in detail: what the Writer and the Reader do, how to write a soul document, a truth and a benefit, the seven rulings, gaps, a failed negotiation, the pause, every option, what a run costs, and how to read the report |
| [`persuasive-walkthrough.md`](persuasive-walkthrough.md) | One persuasive run from the project to its report, step by step, from a scripted run that follows the specification's worked example (illustrative: not a real model run) |
| [`review.md`](review.md) | Review by a second writer: the stages, what happens at each, and what the report shows |
| [`first-persuasive-run.md`](first-persuasive-run.md) | A guide to the first real persuasive run: check the project and the settings, get the request estimate (`--estimate`), run, then read the report, the record and `shannon check` |
| [`checking-a-run.md`](checking-a-run.md) | `shannon check`: what each of the specification's conformance checks looks at |

## Working on the code

| Page | What it covers |
|---|---|
| [`development.md`](development.md) | Setting up, running the tests and the linter, the live tests, testing an install safely, the CI jobs, and making a release |
| [`walkthrough.md`](walkthrough.md) | One real outlined run traced from the brief to the final text: which code did each step, and the numbers it produced |
| [`components.md`](components.md) | How each component works: the Restructurer, the Controller, the planner and interview, the measure stage, the drafter, stitcher and humanizer, and the persuasive flow's Reader and Writer |
| [`python-api.md`](python-api.md) | Using the data model, the Segmenter, the writing-model clients and the scoring model from Python |
| [`run-record.md`](run-record.md) | The record of a persuasive run: the file, every entry kind with its actor and data, and how to write and read it |
| [`persuasive-state.md`](persuasive-state.md) | The state of a persuasive run: what it holds, every operation with what it refuses and the entry it is recorded as, the invariants, and replay from a record |
| [`../architecture/Architecture.md`](../architecture/Architecture.md) | How the program is built, with a diagram of the components and the flow of a run |
| [`../architecture/adrs/`](../architecture/adrs/) | The decision records |
