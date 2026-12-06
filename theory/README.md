# Theory

The theory behind Shannon-Writer, written up as a paper.

## The paper

**An Information-Theoretic Theory of Pleasantness in Art: Predictable Style, Sustained Novelty**
by Ayo Ijidakinro, StockZoomAi (December 5, 2026; revised December 6, 2026). 15 pages.

It defines the "pleasantness" measure that the main [README](../README.md) refers to. A work is
scored in bits, in two parts: how well the listener's sense of the style predicts the work, and
whether every stretch of the work keeps delivering a moderate amount of new information. The
paper uses music as its running example. It is a proposed definition and a method for computing a
score, not an empirical finding.

It was rewritten from the chat transcript in
[this Google Doc](https://docs.google.com/document/d/1ITVN0sno3rQ6EcY6PhhzjUf-G__znLoq0dQXFGXdxqs/edit?usp=sharing).

| File | What it is |
|---|---|
| `information-theoretic-pleasantness.pdf` | The paper. Read this. |
| `information-theoretic-pleasantness.tex` | Its LaTeX source. |
| `worked-example.py` | Recomputes every number in the paper's worked example and checks. |

## Check the numbers

```
python3 worked-example.py
python3 worked-example.py --help
```

It needs only Python 3, takes no input and writes no files. The sequences are seeded, so the
output is the same on every run. Compare it with Table 3 and Sections 3, 4.3, 7.1 and 7.2.

## Rebuild the PDF

The paper was written with the `hal:write-technical-paper` skill (Analytical style). After editing
the `.tex`, rebuild with that skill's build script:

```
~/git/hal/hal-plugin/skills/write-technical-paper/scripts/build-paper --open information-theoretic-pleasantness.tex
~/git/hal/hal-plugin/skills/write-technical-paper/scripts/build-paper --clean information-theoretic-pleasantness.tex
```

`--clean` deletes the build leftovers (`.aux`, `.log` and so on) and keeps the PDF. The build needs
BasicTeX (`brew install --cask basictex`); `build-paper --check` lists anything missing. Plain
`latexmk -pdf information-theoretic-pleasantness.tex` also works.
