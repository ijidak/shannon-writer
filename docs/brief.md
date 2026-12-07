# `brief.toml`: the brief

The brief says what a piece is for. It lives in `brief.toml` in the project folder, and you can
write or edit it by hand. Leave an answer empty and the Planner works it out.

```toml
title = "Stop paying to pay your suppliers"
form = "advertorial"                 # article, advertorial, white paper, sales letter, email...
target_length = 400                  # words
overall_thought = "The service pays for itself by ending late fees and manual entry."
reader_goal = "Learn how the service would save their business money."
reader = "The owner of a small business."
reader_knows = "What an invoice is, and that suppliers charge late fees."
reader_wants = "How much they lose today, what the service costs, when it pays back."
source_material = """
Late fees average 1.5% a month.
Entering one invoice by hand takes 12 minutes.
"""

# Answers the Planner worked out. Every answer not listed here is yours.
derived = ["reader_goal"]

[[headings]]
text = "Where the money goes"
key_points = [
  "The cost of late fees",
  { statement = "The cost of rework after errors", origin = "derived" },
]

[[headings]]
text = "What it costs to fix"
key_points = ["The price", "The payback period"]
```

| Key | Meaning |
|---|---|
| `overall_thought` | The one overall thought the piece conveys |
| `reader_goal` | What the reader wants to get from reading it. Sentences are scored against this |
| `form` | The kind of piece |
| `target_length` | About how many words |
| `title`, `reader`, `source_material` | Optional: the title, who the reader is, and notes to draw on |
| `reader_knows` | What the reader already knows. A sentence that tells them this again is scored as noise, with the reason "known" |
| `reader_wants` | What the reader wants to know as they read |
| `[[headings]]` | The main headings in order, each with the `key_points` it must cover. Your headings keep their wording and order |
| `derived` | The names of the answers above that the Planner filled in. If you rewrite one, take its name off the list |

A heading or key point the Planner added is marked `origin = "derived"`. Anything without that
mark is yours. A misspelt key is reported, not ignored. `reader_knows`, `reader_wants` and the
"known" reason are additions to the specification; ADR
[0002](../architecture/adrs/0002-reader-knowledge-in-the-brief.md) records why.
