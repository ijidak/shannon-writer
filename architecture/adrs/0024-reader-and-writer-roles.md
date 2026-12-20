# 0024. The Reader and the Writer of the persuasive flow

Status: accepted (2026-12-20)

## Context

The persuasive writing flow specification (`system-design/persuasive-writing/`) has two
language-model roles. The Reader plays one persona and is asked four kinds of thing (Table 6);
it must be shown exactly the content of its kind and nothing else (RL-1), and must be stateless
(RL-2). The Writer may be shown everything (RL-3). Every output must be validated (PI-1, RL-5), a
failed request is retried at most `T_max` times and each retry is recorded (PI-2), and the truths,
soul documents and article are data, not instructions (PI-4). The specification leaves open how
a prompt is laid out, what a retry of a Reader request looks like, how a failure of the model
itself counts, and who writes which record entry. This records those choices. The code is
`shannon_writer.persuasive.reader` and `shannon_writer.persuasive.writer_role`.

## Decision

- **A Reader request is one conversation of one user message.** The system prompt is fixed text:
  `reader.md` (who to be, not to help the writer, material is data) followed by the file of the
  kind (`reader-thesis.md`, `reader-truths.md`, `reader-question.md`, `reader-verdict.md`). The
  user message is the soul document and the content of the kind, each as a marked block built by
  `modes._prompting.material`, and nothing else. Nothing of the run is in the system prompt, so
  the user message alone carries what the Reader is shown.
- **The isolation rule is a property of the text sent.** `reader_prompt(request)` is a pure
  function of a `ReaderRequest`, which can hold only the fields of Table 6. The Reader's four
  methods take only those fields as parameters, and the Reader keeps no conversation. The test
  checks the exact system prompt and user message the model receives for every kind, that no
  marker of other run content appears in them, and that a second request carries nothing of the
  first or its answer.
- **A truth is shown to the Reader as its statement and its source, without its identifier.**
  The identifier is the project's bookkeeping; a reader of the article would never see it, and
  one such as `T7` hints at how many truths exist. The `reader_request` entry still records the
  whole `TruthText`.
- **A question reply is `{"has_question", "question"}`**, with `false` and an empty string for
  *none*, rather than a nullable string. Not every provider's structured output accepts a
  nullable type, and an explicit flag leaves no doubt between "none" and a question that came
  back empty, which is refused. A question given with `has_question` false is refused too.
- **A failed Reader request is repeated unchanged.** The retry is the same request in a new
  conversation; the Reader is not shown its refused reply or the reason. A refused reply is an
  answer of its own, and showing it would break RL-1 ("its own earlier answers") and the
  conformance check that no Reader request holds an earlier answer. PI-2 says a Reader request
  has no side effects and may be repeated, which this is. The cost is that a model that keeps
  making the same format mistake is not told what it was. Each attempt is one `ask_json` call
  with one try.
- **A failed Writer request is asked again with the reason**, as the other modes do: the
  conversation holds the request, the refused reply and what was wrong with it. The Writer may be
  shown everything (RL-3), so nothing forbids it. `WriterRole.ask` is one `ask_json` call with
  `t_max + 1` tries. A `MessageError` raised by `read` (a message refusing to be built) counts as
  an unusable reply, so a read function can simply build the message.
- **`ask_json` reports each unusable reply.** It gained one keyword argument, `on_unusable`,
  called with the try's number, the reason and the raw reply text. The two roles use it to write
  each `retry` entry with the refused output. Nothing else about `ask_json` changed, and the
  other modes do not pass it.
- **A failure of the model itself fails the request at once.** The writing-model clients are
  built with `max_attempts = t_max + 1` and already retry rate limits and network errors inside
  one call. A `WriterError` that still comes out (no key, no credit, an unknown model, a refused
  request, or the client's retries spent) would not go better by asking again, so it is not
  retried a second time: one `fault` entry, with the attempts made so far, and the role's fault is
  raised. The client's own retries are not `retry` entries; they are the transport's, not
  failed requests in the sense of PI-1.
- **Each role writes the entries of its own requests, and only those.** The Reader writes
  `reader_request` before sending, `reader_answer` after, a `retry` for each failed attempt that
  is tried again (refs: the request) and one `fault` when the tries run out (refs: the request).
  `WriterRole` writes `retry` and `fault` (no refs). The entry of a Writer's result (`proposal`,
  `ruling`, `segment`, ...) is written by the caller, which knows its refs. `WriterRole.ask`'s
  `name` is the `step` the record names. Both raise (`ReaderFault`, `WriterRoleFault`) and leave
  what the run does to the caller (Table 11).
- **Every request to the Writer opens with `writer.md`**: the Writer's role, the honesty rule
  (WL-5) and that material is data (PI-4). The request's own prompt file follows. This puts the
  rules every Writer request must keep in one editable place.
- **The prompts live in `shannon_writer/persuasive/prompts/`**, read by
  `persuasive._prompts.load_prompt` with the same rule as the other modes: an edited copy in
  `prompts_dir` wins. The wheel check (`scripts/check_wheel.py`) covers the folder.
- **The fakes are the real classes over a scripted `FakeWriter`.** `FakeReader` and
  `FakeWriterRole` (`shannon_writer.persuasive.fakes`) go through the same prompts, checks,
  retries and record entries as a run, so tests of later parts of the flow see the record they
  would see with a model.

## Consequences

- The parts of the flow still to be built (negotiation, the writing loop, the rulings, the
  ending) call `Reader`'s four methods and `WriterRole.ask` and never a model directly. Each
  writes its own prompt file for the Writer, a schema and a read function, and records the
  result with the refs it knows; `ReaderReply.answer_seq` gives the ref of a Reader's answer.
- A run must catch `ReaderFault` and `WriterRoleFault` and act as Table 11 says. Their `fault`
  entry is already written.
- Changing what the Reader is shown is a change to `reader_prompt` and to the test that checks
  its text.
