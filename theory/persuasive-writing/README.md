# Theory: persuasive writing

The theory behind the persuasive writing flow, the first writing type planned for Shannon Writer.
The flow is built as the writing type `persuasive` (`shannon run --type persuasive`; see the
README's "Persuasive writing").

## The paper

**An Adversarial Workflow for Persuasive Writing** by Ayo Ijidakinro (December 20, 2026). 23 pages.

The core claim: a better way to get logical, cohesive writing from a language model is to guide it
with questions from a simulated reader, not with an outline of topics. Divide an article into
segments, each carrying one thought. Cohesive means each segment connects to the one just before
it (a local property). Logical means each segment answers the question that a reader of everything
so far would probably ask next (a global property), measured by the surprisal of that question and,
over a whole article, by perplexity. Logical here means expected by the reader, not deductively
valid. A question tells the model what the next paragraph must
achieve, for whom, and at what point, so the model writes toward something. The paper works the
claim out for persuasive writing.

A persuasive article is written against a simulated reader. A human supplies statements they
vouch for (the truths), benefits a reader might want, and a description of the reader. A writer
first negotiates a thesis with the reader, then writes one paragraph at a time. After each
paragraph the reader reports the first question that comes to mind, and the writer rules on it:
answer it next, bring forward the part that already answers it, record that no truth can answer
it, or decline it. The writer may claim only what rests on a truth.

The paper defines the method and shows six properties: each paragraph written for a question
answers one its reader asked after reading everything before it, which is the sense in which the
draft is logical; the negotiation always ends; the
article's expected length is `(n0 + a) / (1 - a)` paragraphs, where `n0` is the size of the
starting outline and `a` is the chance that a question is accepted; answering the most pressing
doubt first minimizes the doubt a reader carries; every question was asked in the context the
draft gives its reader; and no factual claim enters without a truth behind it. Cohesion is not
among them: the link from each paragraph to the one before it is left to the writer and is not
tested. It is a proposed
method and an analysis of it, not an empirical finding.

It builds on the first paper, [An Information-Theoretic Theory of Pleasantness in
Art](../README.md), and on the [Shannon Ghostwriter specification](../../system-design/README.md),
whose measure-and-edit loop runs on this flow's output.

| File | What it is |
|---|---|
| `adversarial-persuasive-writing.pdf` | The paper. Read this. |
| `adversarial-persuasive-writing.tex` | Its LaTeX source. |
| `worked-example.py` | Recomputes every number in the paper, and checks the length formula by simulation. |

## Check the numbers

```
python3 worked-example.py
python3 worked-example.py --help
```

It needs only Python 3, takes no input and writes no files. The simulation is seeded, so the
output is the same on every run. Compare it with Sections 4.4, 5.5, 7.2, 7.3, 7.4 and 7.7, Table 6 and
Figure 4.

## Rebuild the PDF

The paper was written with the `hal:write-technical-paper` skill (Analytical style). After editing
the `.tex`, rebuild with that skill's build script:

```
~/git/hal/hal-plugin/skills/write-technical-paper/scripts/build-paper --open adversarial-persuasive-writing.tex
~/git/hal/hal-plugin/skills/write-technical-paper/scripts/build-paper --clean adversarial-persuasive-writing.tex
```

`--clean` deletes the build leftovers and keeps the PDF. Plain
`latexmk -pdf adversarial-persuasive-writing.tex` also works.

## License

The paper (the `.tex` source and the `.pdf`) is © 2026 Ayo Ijidakinro and is licensed under the
[Creative Commons Attribution 4.0 International License](https://creativecommons.org/licenses/by/4.0/)
(CC BY 4.0). The full text is in [`../LICENSE`](../LICENSE), which covers this folder. A suitable
credit:

> Ayo Ijidakinro, "An Adversarial Workflow for Persuasive Writing", 2026.
> https://github.com/ijidak/shannon-writer. Licensed under CC BY 4.0.

`worked-example.py` is code and is under the MIT License in the repo's root
[`LICENSE`](../../LICENSE).
