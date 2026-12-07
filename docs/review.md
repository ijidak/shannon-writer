# Review by a second writer

You can set up two writing models from different providers and have the second one challenge the
first one's work. A model from another maker tends to catch faults the first is blind to. Review
is off by default. To turn it on:

```bash
shannon setup                              # answer yes to "Add a second writing model ..."
shannon config set review.enabled true     # or: shannon run --review
```

or put this in `config.toml`:

```toml
[writers.secondary]
provider = "google"          # any provider other than the primary writer's

[review]
enabled = true
stages = ["outline", "draft"]  # add "final" to have the final text read too
rounds = 1                     # critique-and-revise rounds per stage
```

In the harness, `/model` shows who the reviewer is and whether review is on.

What happens at each stage:

| Stage | When | What the reviewer does | What happens next |
|---|---|---|---|
| `outline` | After the outline passes its checks, **before you are asked to approve it** | Critiques it against the brief: a key point missing, the order wrong, an opening that gives too much away | The planner revises once. The revision must pass the same checks (PL-4 to PL-6); if it does not, the original outline is kept. You see what the reviewer said, then the outline to approve |
| `draft` | After the first draft, before it is first measured | Critiques it against the outline and the brief | The drafter revises once. The revision must keep the title and every heading exactly; if it does not, the original draft is kept |
| `final` | After the final text is written and checked | Reads it and notes what you should check | Nothing is rewritten. The notes go into `report.md` |

Review never happens inside the edit loop: there no writing model may change a sentence or its
order (GL-2, RS-5), which is what makes each pass checkable. A redraft for a missing key point is
not reviewed either. If the reviewer fails, the run goes on unreviewed and the record says why.

`report.md` gets a section, "Review by the second writer", saying which stages were reviewed, by
which model, and what it said. The run's record folder gets `review/`: `review.json` with every
critique and its outcome, and each original and revision as a file of its own. `shannon check`
reads a reviewed run as it reads any other.

If review is on but no second writer is configured, `shannon config`, `/config`, `shannon
doctor` and every run say so plainly, and the run goes on without review. `roles.reviewer`
chooses which writer reviews (default `secondary`). ADR
[0017](../architecture/adrs/0017-cross-provider-review.md) records the design.

`tests/test_review.py` covers every stage with two fake writers. A live check (off by default)
has Anthropic plan a tiny made-up outline and Google's `gemini-3.5-flash-lite` review it:

```bash
SHANNON_LIVE_TESTS=1 uv run pytest tests/live/test_review_live.py -v -rs -s
```
