# System design: projects, writing types and the persuasive flow

A companion to the [Shannon Ghostwriter specification](../README.md). The flow it describes is
built as the writing type `persuasive`; ADRs 0020 to 0030 record where the code departs from it
or fills in what it leaves open.

## The document

**The Persuasive Writing Flow: An Adversarial Workflow for the Shannon Ghostwriter.
Implementation-Independent Systems Design Specification** by Ayo Ijidakinro (December 20, 2026).
29 pages. It is a draft until the author has read and accepted it.

It specifies three things.

1. **Projects.** A project is a corpus prepared in advance that holds every set of information a
   run needs: for the persuasive type, the truths, the benefits and the reader personas. A run is
   started by naming a project and a type, and then goes from start to finish with nobody present.
   A run reads the project and never changes it.
2. **Writing types.** The user chooses a type for a run. The type decides which sets of the
   project the run needs, which flow drafts the piece, and which later stages run. What the
   harness does today (plan an outline, draft from it in one pass) becomes the type `Outlined`,
   and stays the default.
3. **The `Persuasive` type**, the first new one. It applies the theory in
   [`../../theory/persuasive-writing/`](../../theory/persuasive-writing/README.md). The project holds
   truths, benefits and reader personas, each persona with a soul document. A Writer and a
   simulated Reader first negotiate a thesis and the truths that prove it. The Writer then writes
   one segment at a time; after each, the Reader reports the first question that comes to mind and
   the Writer rules on it. A conclusion and a Reader verdict follow, then the existing editing loop
   and final draft, then a second verdict. Every turn goes into an append-only record.

Like the base specification, it says what a correct implementation must do (numbered MUST /
SHOULD / MAY requirements, data and state, algorithms in pseudocode, messages, guarantees, failure
behaviour and conformance checks) and does not choose a model, a language or a file format.

| File | What it is |
|---|---|
| `persuasive-writing-flow-design-spec.pdf` | The specification. Read this. |
| `persuasive-writing-flow-design-spec.tex` | Its LaTeX source, including the diagrams. |
| `worked-example.py` | Recomputes every number in the specification. |

## Where to look

| If you want | Go to |
|---|---|
| What changes in the existing harness, in one table | Section 1.3, Table 1 |
| What a project is and what it must hold | Section 2.2 (PJ-1 to PJ-8, IN-1 to IN-4) and Section 4.1 |
| Why a run can be left unattended, and the most requests it can make | Section 7, Proposition 3 |
| What a writing type is and must provide | Section 2.2 (WT-1 to WT-7) and Section 5.1 |
| The numbered requirements | Section 2.2 |
| Every limit, with its name and default | Section 2.3, Table 3 |
| The diagram of types, and a walk through one article | Section 3 |
| The states of a run, and what the Reader is shown | Sections 4.4 and 4.5 |
| The algorithms: negotiation, writing loop, ending | Section 5 |
| The seven rulings on a Reader's question | Section 5.5, Table 7 |
| What is handed to the editing loop | Section 5.6, Table 8 |
| The record of a run | Section 6, Table 10 |
| What happens when something fails | Section 8 |
| The worked example, and how many model requests a run takes | Sections 9.2 and 9.3 |
| The choices still open for the author | Section 10.2 |

## Check the numbers

```
python3 worked-example.py
python3 worked-example.py --help
```

It needs only Python 3, takes no input and writes no files. The figures are counts and model
estimates, not measurements of a real run. Compare the output with Sections 2.3, 7, 9.2 and 9.3.

## Rebuild the PDF

The document was written with the `hal:write-technical-paper` skill (Specification style). After
editing the `.tex`, rebuild with that skill's build script:

```
~/git/hal/hal-plugin/skills/write-technical-paper/scripts/build-paper --open persuasive-writing-flow-design-spec.tex
~/git/hal/hal-plugin/skills/write-technical-paper/scripts/build-paper --clean persuasive-writing-flow-design-spec.tex
```

`--clean` deletes the build leftovers and keeps the PDF. Plain
`latexmk -pdf persuasive-writing-flow-design-spec.tex` also works.

## License

The document (the `.tex` source and the `.pdf`) is © 2026 Ayo Ijidakinro and is licensed under the
[Creative Commons Attribution 4.0 International License](https://creativecommons.org/licenses/by/4.0/)
(CC BY 4.0). The full text is in [`../LICENSE`](../LICENSE), which covers this folder. A suitable
credit:

> Ayo Ijidakinro, "The Persuasive Writing Flow: An Adversarial Workflow for the Shannon
> Ghostwriter", 2026. https://github.com/ijidak/shannon-writer. Licensed under CC BY 4.0.

`worked-example.py` is code and is under the MIT License in the repo's root
[`LICENSE`](../../LICENSE).
