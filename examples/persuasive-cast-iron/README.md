# Example project: Brindlecast Ironware (made up)

A complete [project](../../docs/projects.md) for the persuasive writing flow: everything a run of
type `persuasive` needs to write an article with nobody present. It is the example the
documentation refers to, the project the specification's worked example (Section 9.2 of
[the persuasive writing flow specification](../../system-design/persuasive-writing/persuasive-writing-flow-design-spec.pdf))
can be followed in, and the input of the first real run.

**Brindlecast Ironware is made up.** It is not a real company, and so is everything about it: its
pans, their weight and price, its seasoning, its guarantee and its returns terms. The two readers
are made up too. No real person, company or customer is described. The general facts about cast
iron and nonstick pans (every truth that does not name Brindlecast) are true and were checked
against care guides from cast-iron makers and the Wikipedia article "Cast-iron cookware".

The subject matches the recorded example run in `tests/fixtures/reorder-margin-run`, which is
about seasoning a cast-iron pan.

## Check it

From the root of the repository:

```bash
shannon project check --type persuasive --project examples/persuasive-cast-iron
shannon project show --project examples/persuasive-cast-iron
```

`check` prints that the project is complete and exits 0. `show` prints the name, the version,
the counts and every item. Neither changes a file. To try a run on it later, copy the folder
somewhere else first: a run writes `final.md`, `report.md` and `.shannon/` into its project folder.

## The files

| File | What it is for |
|---|---|
| `project.toml` | The name, and `type = "persuasive"`. It sets no `[defaults]`, so a run chooses the persona, the benefit, the starting truth and the length itself and gives its reasons. |
| `truths.md` | 25 truths, one statement each, most with a `Source:` line. These are the only claims a run may make. The note at the top of the file is ignored by the program. |
| `benefits.md` | 3 benefits a reader might want. B3 cannot be supported (see below). |
| `personas/induction-cook.md` | The reader of the specification's scenario: a home cook who has thrown away two nonstick pans, cooks on induction, and distrusts anything that sounds like upkeep. |
| `personas/weekend-searer.md` | A second reader, so that choosing a reader is a real choice: a retired cook who already believes cast iron sears well, but doubts he can lift it and fears scratching his landlord's glass hob. |

Each persona file is a soul document: the simulated Reader is told to be this person and to
answer as they would. Each says who the reader is, what they already believe, what they need,
when they doubt a claim, and what settles the doubt, written as prose about a person.

## The truths

Truths that name Brindlecast are the seller's own claims and are invented (T1, T5, T6, T21, T25).
Their source line says so. All the others are general facts.

The six truths of the specification's worked example keep their numbers and meaning:

| Here | Specification | Statement |
|---|---|---|
| T1 | t1 | A Brindlecast pan is one piece of iron with no nonstick coating to wear off |
| T2 | t2 | Seasoning is oil baked onto the iron, redone at home in about an hour |
| T3 | t3 | Surface rust can be scrubbed off and the pan seasoned again |
| T4 | t4 | Cast iron works on gas, electric and induction hobs and in the oven |
| T5 | t5 | Brindlecast guarantees the pan for life against cracking |
| T7 | t7 | A nonstick coating wears with use and cannot be renewed at home |

Two things are left out on purpose, because the worked example needs them missing:

- **No truth about cooking acidic food**, such as tomato sauce. In the example the Reader asks
  "Can I cook tomato sauce in it?" and the Writer must rule it a gap, because no truth answers it.
  The induction cook's soul document mentions that she often makes a tomato sauce, so the question
  is a natural one for her.
- **No truth about who founded the company**, so that "Who founded the company?" is beside the
  point and is rejected.

## The benefits, and a thesis for each

- **B1: Stop replacing frying pans.** A thesis the truths support is the specification's own:
  *a cast-iron pan is the last frying pan you need to buy, because nothing on it can wear out that
  you cannot restore yourself.* It rests on T7 (nonstick wears and cannot be renewed), T1 (no
  coating to wear off), T2 (seasoning is redone at home in an hour), T3 (rust comes off) and T5
  (guaranteed against cracking), with T13, T14 and T24 to answer doubts about upkeep. It suits the
  induction cook.
- **B2: A proper brown crust on a steak, cooked at home.** A thesis the truths support: *a
  preheated cast-iron pan browns a steak instead of steaming it, because it holds enough heat not
  to cool when the cold meat goes in, and it can go on to finish in the oven.* It rests on T18
  (holds heat, browns instead of steaming), T17 (preheat it for a few minutes), T4 (works on any
  hob and in the oven), with T19, T20, T21 and T22 to answer doubts about the hot handle, the
  weight and the glass hob. It suits the weekend searer.
- **B3: Cook without any fat.** **This is the benefit the truths cannot support.** No truth says
  cast iron needs no fat, and several say the opposite: seasoning is oil (T2, T9), cooking with
  fat builds it (T10), and food releases best with a little fat (T11). A run given B3 should fail
  to agree a thesis with the Reader and end as Rejected with the reason *no agreement*, as in the
  specification's "A run that fails". That failure is the point: it shows the human that the truths
  do not reach that benefit.

## How the general facts were checked

Each general truth was checked against at least one of: cast-iron makers' care and troubleshooting
guides (re-seasoning at 230 to 260 C for an hour, scrubbing rust off with steel wool, no
dishwasher, metal utensils are fine, lifting a pan on a glass hob), the Wikipedia article
"Cast-iron cookware" (seasoning as polymerised oil, poor conduction and uneven heating, heat
retention, soap, dishwasher, pans from the 1800s still in use, cast iron denser and thicker than
aluminium), America's Test Kitchen (soap, heat retention when searing), and nonstick makers' care
guides (coatings wear with use; metal utensils and very high heat wear them faster; the coating is
sintered in a factory oven and cannot be put back at home). A claim that could not be confirmed was
left out.
