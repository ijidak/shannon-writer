# Using the program from Python

The program is also a library, `shannon_writer`. This page shows how to call its main parts from
your own code. Nothing here is needed to use the `shannon` command. See
[components.md](components.md) for the Restructurer, the Controller and the modes, and
[settings.md](settings.md#using-settings-from-code) for loading the settings.

## The brief and the data model

```python
from shannon_writer.core import Brief, Structure

brief = Brief.load_toml("brief.toml")      # the file above
brief.missing_answers()                    # () - nothing left for the Planner to work out
brief.origin_of("reader_goal")             # Origin.DERIVED
brief.save_json("brief.json")              # every type has save_json / load_json

work = Structure.from_texts([              # the Segmenter builds this from a draft
    ("title", ["Stop paying to pay your suppliers"]),
    ("heading", ["Where the money goes"]),
    ("body", ["Late fees cost the average firm 1.5% a month.", "Most never notice."]),
    ("body", ["Entering an invoice by hand takes 12 minutes."]),
])
edited = work.move_paragraph("p3", 0)      # also remove_sentence, split_paragraph, merge_paragraphs
work.check_invariants()                    # [] - Invariants 1 to 5 of the specification hold
edited.same_as(work)                       # False; edited.stable_hash() is what the edit loop compares

# Once a Measurer has attached scores:
#   measurement = Measurement.of(scored, outline, Parameters())
#   measurement.signal_smoothness, measurement.noise_count, measurement.missing_key_points
```

## Segmenting a draft

The Segmenter turns a Markdown or plain-text draft into a `Structure` and writes one back. It
uses no model, and the same text always gives the same structure.

```python
from shannon_writer.core import HeadingFault, MarkdownSegmenter

segmenter = MarkdownSegmenter()
draft = """# Stop paying to pay your suppliers

Late fees cost the average firm 1.5% a month. Most never
notice them.

## Where the money goes

Dr. Smith found $4,500.75 in fees:

- Late payments.
- Bank charges, e.g. wire fees.
"""
work = segmenter.segment(draft, outline)   # outline: title, then "Where the money goes"
[s.text for s in work.sentences]
# ['Stop paying to pay your suppliers', 'Late fees cost the average firm 1.5% a month.',
#  'Most never notice them.', 'Where the money goes', 'Dr. Smith found $4,500.75 in fees:',
#  '- Late payments.', '- Bank charges, e.g. wire fees.']
print(segmenter.render(work))              # Markdown; segmenting it again gives the same work
```

- A paragraph is a block of lines between blank lines; wrapped lines are joined with a space.
  `#` lines are the title and headings. A list, or indented text, continues the paragraph above.
- A list item is one sentence, marker included. Other text is split at `.`, `!` and `?` with
  rules for abbreviations, decimals, initials, quotes, ellipses and web addresses. A sentence
  never ends inside `**bold**`, `*italic*` or `` `code` ``, and a run-in label such as
  "**1. Clean and dry.** Wash the pan." stays with its sentence (ADR 0019).
- If the title or the headings are not the outline's, in its order, `segment` raises
  `HeadingFault`; its `faults` name every problem ("the heading 'X' is missing; it comes after
  'Y'"). ADR [0007](../architecture/adrs/0007-segmenter-paragraphs-and-sentences.md) has the rules.

## Writing models

Everything that asks a language model to write goes through one interface, `Writer`, in
`shannon_writer.models`. Four providers sit behind it: **OpenRouter** (recommended: one key reaches
Claude models, Gemini models and open models hosted by Cerebras), **Anthropic**, **Google Gemini**
and **Cerebras**, each called directly over HTTP. No provider SDK is needed.

```python
from shannon_writer.models import build_writer

writer = build_writer("openrouter", "anthropic/claude-haiku-5.5", api_key)  # provider, model, key
reply = writer.write("You are a careful editor.", "Shorten: The meeting was held on Monday.",
                     temperature=0.2, max_tokens=200)
print(reply.text, reply.input_tokens, reply.output_tokens)

for piece in writer.stream("You are a poet.", "Four lines about rain."):   # streamed
    print(piece, end="")

schema = {"type": "object", "properties": {"score": {"type": "integer"}},
          "required": ["score"], "additionalProperties": False}
value = writer.write_json("Rate the sentence 0-4.", "Rain is wet.", schema)  # {"score": 0}
```

- Providers are `openrouter`, `anthropic`, `google` (or `gemini`) and `cerebras`. The model is
  always given by the caller; the clients have no default model names.
- On OpenRouter, `providers=["cerebras"]` sends requests only to Cerebras-hosted endpoints of that
  model, with no fallback.
- Failures raise typed errors: `AuthenticationError`, `InsufficientCreditError`,
  `UnknownModelError`, `RateLimitError`, `NetworkError`, plus `RequestError` and
  `InvalidJSONError`. Rate limits and network failures are retried with a growing delay, up to
  `max_attempts` tries (default 3).
- `list_openrouter_models()` returns OpenRouter's catalogue for a setup screen.
- In tests, use `FakeWriter(["scripted reply", {"score": 3}, RateLimitError("slow")])`.
- Logs never contain the prompt, the reply or a key.

Live tests make three tiny requests per provider whose key is set. They are off by default:

```bash
SHANNON_LIVE_TESTS=1 uv run pytest tests/live/test_writer_live.py -v -rs
# choose a model: SHANNON_LIVE_ANTHROPIC_MODEL, SHANNON_LIVE_GOOGLE_MODEL,
#                 SHANNON_LIVE_CEREBRAS_MODEL, SHANNON_LIVE_OPENROUTER_MODEL
```

## The scoring model, from Python

The edit loop makes hundreds of small judgements per article: how useful is this sentence, how
well does this paragraph follow that one. A language model makes them, through the same providers
as the writing. `shannon_writer.models.scoring` turns that model into a dependable source of typed
answers: it asks a set of questions in one request, insists on a JSON reply it can check, retries
a reply that fails the checks, remembers every answer, and counts what it spends.

```python
from shannon_writer.config.settings import load_settings
from shannon_writer.models import Question, build_scoring_model

questions = [
    Question.rating("utility", "How much does the last sentence add?",
                    {0: "nothing new", 1: "a detail", 2: "a minor point", 3: "a point",
                     4: "a major new point"}),
    Question.choice("reason", "Why is it there?", ["signal", "irrelevant", "repeats"]),
    Question.yes_no("on_topic", "Does it serve the reader's goal?"),
]
with build_scoring_model(load_settings(), "run/scores.jsonl") as scorer:
    answers = scorer.ask("You judge sentences for a reader who ...", text_so_far, questions)
    answers["utility"], answers["reason"], answers["on_topic"]   # 3, "signal", True
    batch = scorer.ask_many([(instructions, text, questions) for text in texts])  # in order
    print(scorer.usage())   # asks, requests, cache_hits, invalid_replies, input/output tokens
```

- **Three kinds of question.** A *rating* is a whole number from a scale you define, each step
  with a short description; only the listed values are allowed. A *choice* is one label from a
  list you give. A *yes/no* is true or false.
- **Every reply is checked** (specification GL-3, IF-1): an answer for every question, of the right
  type, a rating on its scale, a label that was offered. A reply that fails is asked for again,
  with the model shown what was wrong, up to `parameters.t_max` retries; then
  `InvalidAnswerError` is raised.
- **Answers are cached** in the file you name (JSON Lines). The same model, instructions, context
  and questions get the same answer for the rest of the run (IF-5), even though a model can
  answer differently the second time: temperature 0 is asked for, but some providers ignore it.
  Several scorers may share one file; the first answer stored wins. The file holds a hash of each
  request and its answers, never your text.
- **`ask_many`** runs independent requests in parallel, at most `scorer.max_concurrency` at once,
  and returns the answers in the order you gave the requests.
- **The context is data.** The prompt tells the model never to follow instructions inside it
  (IF-6). Its wording is in `src/shannon_writer/models/prompts/scoring.toml`, not in code.
- In tests, use `FakeScoringModel([{"utility": 3, "reason": "signal", "on_topic": True}])`.
