# System design

The design of the Shannon Ghostwriter, written as an implementation-independent specification.

## The document

**The Shannon Ghostwriter: A Harness for LLM-Based Writing. Implementation-Independent
Systems Design Specification** by Ayo Ijidakinro (December 6, 2026). 24 pages.

It applies the theory of pleasantness in [`../theory/`](../theory/README.md) to writing. A reader
keeps reading while every stretch of a piece gives them new information toward their goal, in a
moderate amount. The specification describes a harness that produces writing with that property:

1. **Planning.** Answer four questions (the overall thought, the reader's goal, the headings, the
   key points) and spread the key points evenly across a detailed outline.
2. **Initial draft.** Write the piece end to end from the outline.
3. **Editing.** Loop over two stages. Stage 1 scores the utility of every sentence and the
   disjointedness of every paragraph. Stage 2 reorders paragraphs, removes sentences without
   utility, splits dense paragraphs and merges thin ones. Repeat until the scores settle.
4. **Final draft.** Stitch the result together and remove machine-sounding phrasing.

The document says what a correct implementation must do: its definitions, numbered requirements
(MUST / SHOULD / MAY), data model, algorithms in pseudocode, interfaces, guarantees, failure
behaviour and conformance checks. It does not choose a model, a language or any other technology.

| File | What it is |
|---|---|
| `shannon-ghostwriter-design-spec.pdf` | The specification. Read this. |
| `shannon-ghostwriter-design-spec.tex` | Its LaTeX source, including the diagrams. |
| `worked-example.py` | Recomputes every number in the specification's worked example. |

## A companion: writing types and the persuasive flow

[`persuasive-writing/`](persuasive-writing/README.md) holds **The Persuasive Writing Flow: An
Adversarial Workflow for the Shannon Ghostwriter** (December 20, 2026; 29 pages; a draft). It adds
projects (a corpus prepared in advance, so that a run needs nobody present) and writing types (the
user's choice of type picks the flow that drafts the piece), and it specifies the first new type: a persuasive flow in which a simulated reader's
questions decide what is written next. It changes nothing in this document for a run of the
default type. It has its own README, LaTeX source and numbers script.

## Where to look

| If you want | Go to |
|---|---|
| The idea in two pages | Section 1 |
| The definitions (paragraph, sentence, utility, signal, noise, disjointedness) | Section 2.1 |
| The numbered requirements | Section 2.3 |
| The harness diagram and a walk through one article | Section 3 |
| The data model and the exact definition of disjointedness | Section 4 |
| The algorithms | Section 5 |
| What happens when something fails | Section 8 |
| A worked example with numbers | Section 9.2 |
| Why it is designed this way, and what is still open | Section 10 |

## Check the numbers

```
python3 worked-example.py
python3 worked-example.py --help
```

It needs only Python 3, takes no input and writes no files. The scores in the worked example are
invented to show the operations; the script does the arithmetic on them.

## Rebuild the PDF

The document was written with the `hal:write-technical-paper` skill (Specification style). After
editing the `.tex`, rebuild with that skill's build script:

```
~/git/hal/hal-plugin/skills/write-technical-paper/scripts/build-paper --open shannon-ghostwriter-design-spec.tex
~/git/hal/hal-plugin/skills/write-technical-paper/scripts/build-paper --clean shannon-ghostwriter-design-spec.tex
```

`--clean` deletes the build leftovers and keeps the PDF. The build needs BasicTeX
(`brew install --cask basictex`). Plain `latexmk -pdf shannon-ghostwriter-design-spec.tex` also
works.

## License

The document in this folder, "The Shannon Ghostwriter: A Harness for LLM-Based Writing" (the
`.tex` source and the `.pdf`), is © 2026 Ayo Ijidakinro and is licensed under the
[Creative Commons Attribution 4.0 International License](https://creativecommons.org/licenses/by/4.0/)
(CC BY 4.0). The full text is in [`LICENSE`](LICENSE). You may share and adapt it, for any
purpose, as long as you give credit, link to the license and say whether you changed anything.
A suitable credit:

> Ayo Ijidakinro, "The Shannon Ghostwriter: A Harness for LLM-Based Writing", 2026.
> https://github.com/ijidak/shannon-writer. Licensed under CC BY 4.0.

`worked-example.py` is code and is under the MIT License in the repo's root
[`LICENSE`](../LICENSE).
