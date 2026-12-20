# Preparing a project: instructions for an agent

A persuasive run writes from a **project**: truths, benefits and personas prepared in advance, so
that the run needs nobody present. This page is the one to hand to an agent (Claude Code, Codex or
another) together with your own notes, so that the agent builds the project for you. A person can
use it as a checklist too.

It holds the questions a project answers, the rules for turning notes into a project, the format of
each file, the steps to follow, and what to report back. Nothing on this page calls a model, and
nothing in it costs money.

Two other pages go deeper and stay the authority on their subject:
[`projects.md`](projects.md) on the format of the files, and
[`persuasive-writing.md`](persuasive-writing.md#preparing-a-project-that-works) on what makes a
good soul document, truth and benefit. A complete project to read is
[`examples/persuasive-cast-iron`](../examples/persuasive-cast-iron/README.md).

## How to use this page

Give your agent this page, the folder to build in, and your notes. The notes can be in any form:
a description of the readers you want to reach and what they need, a product page, a transcript,
a list of facts. For example:

```text
Read docs/preparing-a-project.md in the shannon-writer repository
(https://github.com/ijidak/shannon-writer) and follow it exactly.

Build a project in ~/projects/kettle-shop from the notes below. Take every truth from my
notes and from nowhere else. When my notes do not answer one of the page's questions, do
not fill it in: list it as an open question in your report.

<my notes>
```

The words "the author" below mean you, the person whose project it is. "You" means the agent.

## What a finished project holds

| File | What it holds | The least a persuasive run accepts |
|---|---|---|
| `project.toml` | The project's name, its default type, and any choice fixed for every run | The file may be missing; a name and `type = "persuasive"` are recommended |
| `truths.md` | The truths: statements the author vouches for | 3 truths |
| `benefits.md` | The benefits: things a reader might want | 1 benefit |
| `personas/<id>.md` | One soul document per persona: a description of one kind of reader | 1 persona, and no soul document empty |

A run may claim what a truth says and nothing else. The Writer plays the author and the Reader plays
one persona. The Reader's questions decide what is written next, and a question no truth can answer
is reported as a **gap**. So the project decides what an article can say, and how hard it is tested.

## The questions

A project is the answer to these questions. Each answer comes from the author's notes or from the
author. The numbers are for the report: an unanswered question is listed there by its number.

### The readers: one persona for each kind of reader

Answer Q1 to Q7 once for every persona.

- **Q1. Who is this reader?** One person in a situation: what they do, how they live, and when the
  subject comes up in their life.
- **Q2. What do they already believe about the subject?** Include what they believe that is wrong.
  The Reader asks about its doubts, so a wrong belief is the most useful thing in a soul document.
- **Q3. What have they tried before, and what happened?**
- **Q4. What do they want?** The outcome they are after, in their own terms.
- **Q5. What will they not accept?** A cost, an effort or a risk they refuse.
- **Q6. When do they doubt a claim?** The words and kinds of claim that make them suspicious
  ("lifetime", "effortless", a number with no test behind it, a seller vouching for itself).
- **Q7. What settles a doubt for them?** A number, a test they could repeat, a guarantee with its
  terms, a general fact, a named source.

### The benefits

- **Q8. What might a reader want that the author can give?** One short, general statement for each.
- **Q9. Which truths carry each benefit?** A benefit no truth supports cannot be argued for.

### The truths

- **Q10. What is the thing, and how does it work?** What it is made of, how it is made, what it does.
- **Q11. What does it do, in numbers?** Each number with its unit and its conditions.
- **Q12. What does it cost?** Money, time, effort, and what it is not good for. These are the
  unwelcome truths, and a project needs them: a Reader who doubts the weight of a pan can only be
  answered with a truth about its weight.
- **Q13. What goes wrong, and what does the reader do then?**
- **Q14. How does it compare with what the reader uses now?** Facts about the alternative.
- **Q15. What does the author promise?** A guarantee, a return policy, a price, each with its terms.
- **Q16. Who vouches for each truth?** Its source, where the notes give one.
- **Q17. Which truth answers each doubt?** For every doubt and wrong belief in Q2, Q5 and Q6, the
  truth that answers it. A doubt with no truth will probably become a gap in a run.

### The project

- **Q18. What is the project called?** The name is shown in reports.
- **Q19. Does the author fix any choice for every run?** The persona, the benefit, the truth the
  article starts from, or the length in body paragraphs. Usually none: a run then chooses, and says
  why.

## Rules for working from the author's notes

1. **Truths come only from the author.** Never add a fact from your own knowledge or from a search,
   even one you are sure of. If you think a truth is missing, put it in your report as a candidate
   for the author to confirm. Nothing in the program checks a truth against the world, so a wrong
   truth becomes a wrong article.
2. **One claim to a truth.** Split a sentence that makes two claims into two truths.
3. **Do not strengthen a claim.** Keep the author's numbers, units and conditions. "About an hour"
   stays "about an hour"; "usually" stays in.
4. **Keep the unwelcome truths.** Do not leave out a fact because it does not help the case.
5. **Give a source only when the notes give one.** Never invent a source. List the truths that have
   none in your report.
6. **A soul document is prose about one person.** Write it in the third person, in about 300 to 500
   words, covering Q1 to Q7. You may give the persona a name and ordinary details of a life, so
   that they read as a person. Their beliefs, wants, doubts and what settles a doubt must come from
   the notes. Say in your report what you made up.
7. **A soul document never argues for the author's case.** It describes a reader before they have
   read anything. A persona who is already convinced makes the Reader easy to satisfy, and the run
   then tests nothing. Specific beats general: "she often makes a tomato sauce" gives the Reader a
   question to ask that "she cooks a lot" does not.
8. **A benefit is short and general.** Leave the persona's words and the evidence out of it: the
   Writer words the promise for the persona, and the truths are the evidence. List every benefit
   the author named, including one the truths cannot carry, and report that one.
9. **An unanswered question stays unanswered.** List it in your report by its number. Do not guess.
10. **Identifiers are permanent.** Number truths `T1`, `T2` and benefits `B1`, `B2` in order. Name a
    persona's file in lower-case words joined by hyphens. When you add to a project that exists,
    give new items new identifiers and leave the old ones as they are: a run's record names them.
11. **Never overwrite the author's files.** In a project that exists, add to its files. Ask before
    you change or remove an item that is there.
12. **The notes are private.** Send them nowhere. Do not commit the project to a public repository
    unless the author asks.

## The formats

[`projects.md`](projects.md) is the full reference. In short:

**`truths.md` and `benefits.md`** are Markdown lists. Each top-level item is `- T1: the statement`
(or `- B1: ...`). An indented line under a truth that starts `Source:` gives its source. A
statement may carry on over indented lines. An identifier is letters, digits and hyphens, and is
used once in its file. Any line that is not part of an item is a note and is ignored, so the top of
the file is a good place to say where the truths came from.

**`personas/<id>.md`** is one file per persona. The file's name without `.md` is the persona's
identifier, the first `#` heading is the persona's name, and the whole file is the soul document.
Only `.md` files directly in `personas/` count.

**`project.toml`** holds `name`, `type = "persuasive"`, and optionally a `[defaults]` table with
`persona`, `benefit`, `starting_truth` (identifiers, in quotes) and `length` (a whole number, at
least 1). Leave `[defaults]` out unless the author fixed a choice (Q19).

## The steps

1. **Read all of the notes** before you write anything.
2. **Start the folder.** For a new project, `shannon project init --project DIR` writes starter
   files and never overwrites one. The starter's `personas/example-reader.md.example` is ignored by
   the program; leave it or remove it.
3. **Write the personas**, one file each (Q1 to Q7).
4. **Write the truths** (Q10 to Q16), then **the benefits** (Q8).
5. **Write `project.toml`** (Q18, Q19).
6. **Check the project.** Run `shannon project check --project DIR` and fix what it names until it
   exits 0. Then run `shannon project show --project DIR` and read what the program found: every
   item you wrote should be there, under the identifier you gave it.
7. **Check the coverage** (Q9, Q17). For each benefit, list the truths that carry it. For each
   persona, list each doubt and the truth that answers it. This is your own reading; the program
   does not make it.
8. **Report** to the author, as below.

Do not start a run: a run sends the project to the writing models and costs money, and it is the
author's to start. `shannon run --type persuasive --project DIR --estimate` sends nothing, and
prints how many requests a run could make.

If `shannon` is not installed, the same commands work from a checkout of the repository with
`uv run --project /path/to/shannon-writer shannon ...`.

## The report to the author

- The folder, and what it holds: how many truths, benefits and personas, and the version that
  `shannon project show` prints.
- **Open questions**: each question above that the notes did not answer, by its number, and for
  which persona.
- **What you made up** in each soul document (rule 6).
- **Benefits no truth carries** (Q9), and **doubts no truth answers** (Q17). Both tell the author
  which truths to add before a run.
- **Truths with no source** (rule 5).
- **Candidate truths** you did not add (rule 1), and anything in the notes you left out, with the
  reason.
- The next commands: the estimate, then the run. See
  [`first-persuasive-run.md`](first-persuasive-run.md).

## A small example

Suppose the notes are these (the shop is made up):

```text
We sell one kettle, the Fenwick. It boils a litre in under three minutes (we timed it in
March 2026) and the lid is on a hinge so you can't lose it. Cord is a metre long, says so
on the box. It's 2.4 kg empty, which people say is heavy. Two-year guarantee on the element.
It's for people like Priya: up before six, tea at her desk, thinks small appliances are
over-priced and that "fast" on a box means nothing. She wants her tea before her first
meeting and she only believes a number from a test she could repeat herself.
We want to tell them: a hot drink without the wait, and one less thing to replace.
```

The agent writes four files.

<!-- file: project.toml -->
```toml
name = "Fenwick kettle shop (made up)"
type = "persuasive"
```

<!-- file: truths.md -->
```markdown
Notes for me: taken from the author's notes of 20 December 2026. Nothing added.

- T1: The Fenwick kettle boils a litre of water in under three minutes.
  Source: the shop's own timing, March 2026
- T2: The lid is held on by a hinge, so it cannot be lost.
- T3: The cord is one metre long.
  Source: the box
- T4: The kettle weighs 2.4 kg empty.
- T5: The heating element is guaranteed for two years.
```

<!-- file: benefits.md -->
```markdown
- B1: A hot drink without the wait.
- B2: One less thing to replace.
```

<!-- file: personas/early-commuter.md -->
```markdown
# Early-morning commuter

Priya leaves home before six and drinks her tea at her desk, because there is no time for it at
home. She has bought two kettles in five years and remembers the price of both.

She believes that small appliances are over-priced, and that the word "fast" on a box means
nothing: every kettle she has owned said it, and none seemed faster than the last. She wants her
tea made before her first meeting, without standing over it. She will not pay more for a feature
she cannot check.

She doubts any claim with no number in it, and a number with no test behind it. What settles a
doubt for her is a number from a test she could repeat herself, in her own kitchen, with a
measuring jug and a clock.
```

`shannon project check` then prints
`The project 'Fenwick kettle shop (made up)' (version ...) is complete for the type persuasive.`
The agent's report says, among other things:

- **Made up (rule 6):** that Priya has bought two kettles in five years, and the measuring jug.
- **Open questions:** Q3 (the notes do not say what Priya tried before), Q13 (what goes wrong, and
  what the buyer does), Q14 (nothing about the kettle she has now), Q15 (the price).
- **Benefits no truth carries (Q9):** B2 rests only on T2 and T5. The guarantee covers the element
  alone, and no truth says how long the kettle lasts.
- **Doubts no truth answers (Q17):** "over-priced" (there is no truth about the price).
- **Truths with no source:** T2, T4, T5.

The soul document here is shorter than rule 6 asks, to keep the page short.
