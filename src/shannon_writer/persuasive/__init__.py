"""The persuasive writing flow: an adversarial way of writing in which a Writer model and a
simulated Reader model agree on a thesis, then build an article one segment at a time.

The design is ``system-design/persuasive-writing/persuasive-writing-flow-design-spec.pdf``.
``parameters`` holds the limits of a run (Table 3); ``messages`` the messages between the
Writer, the Reader and the Controller (Table 9); ``record`` the append-only record of a run
(Table 10, RC-1 to RC-5), whose entries ``docs/run-record.md`` lists; ``state`` the state of a
run and the rules for changing it (Section 4), which ``docs/persuasive-state.md`` describes.
``reader`` is the simulated Reader (Table 6, RL-1, RL-2) and ``writer_role`` the doorway through
which the flow asks the Writer for anything (RL-3); both retry and record as PI-1 and PI-2 ask.
``fakes`` holds scripted stand-ins for both, for tests. ``negotiation`` is the first phase of a
run: setup and the negotiation of a thesis and its truths (Algorithm 2). ``loop`` is the writing
loop (Algorithm 3): the title, then one consultation, one ruling and one segment at a time.
``ending`` is the last phase of drafting: the conclusion, the Reader's verdicts, the revision
passes and the verdict on the final text. ``handover`` hands the finished draft to the edit loop
and the final draft of the base specification and traces each final paragraph to its truths
(Section 5.6). ``conformance`` checks a finished run against Table 12 from its record alone
(``shannon check``); import it from ``shannon_writer.persuasive.conformance``.
"""

from shannon_writer.persuasive.ending import (
    EndingEnd,
    EndingResult,
    FinalVerdict,
    final_verdict,
    introduction,
    run_ending,
)
from shannon_writer.persuasive.handover import (
    DisplacedAnswer,
    EditingPlan,
    HandoverError,
    HandoverResult,
    ParagraphTruths,
    Redraft,
    Tracing,
    editing_plan,
    hand_over,
)
from shannon_writer.persuasive.loop import LoopEnd, LoopResult, write_draft
from shannon_writer.persuasive.messages import (
    CONCLUSION,
    TITLE,
    EditingBrief,
    EditingKeyPoint,
    MessageError,
    NegotiationCase,
    NegotiationDecision,
    NewPart,
    Ordering,
    Part,
    PartOrigin,
    Pause,
    PauseChoice,
    Proposal,
    ReaderQuestion,
    ReaderRequest,
    ReaderRequestKind,
    ReaderVerdict,
    Rewrite,
    RewriteCause,
    Ruling,
    RulingKind,
    Segment,
    Selection,
    TruthText,
    Verdict,
    reader_answer_from_dict,
)
from shannon_writer.persuasive.negotiation import (
    NegotiationOutcome,
    NegotiationResult,
    fixed_choices,
    negotiate,
    setup_and_negotiate,
    setup_selection,
)
from shannon_writer.persuasive.reader import Reader, ReaderFault, ReaderReply
from shannon_writer.persuasive.record import (
    RECORD_FILE,
    Actor,
    Entry,
    EntryKind,
    RecordContents,
    RecordError,
    RecordWriter,
    read_record,
)
from shannon_writer.persuasive.state import (
    Agreement,
    Gap,
    GapSource,
    OutlineChange,
    OutlineChangeKind,
    Phase,
    Question,
    Replay,
    ReplayError,
    ReplayStep,
    RulingEffect,
    RunState,
    StateError,
    WrittenSegment,
    check_invariants,
    render_article,
    replay,
)
from shannon_writer.persuasive.writer_role import WriterRole, WriterRoleFault

__all__ = [
    "CONCLUSION",
    "RECORD_FILE",
    "TITLE",
    "Actor",
    "Agreement",
    "DisplacedAnswer",
    "EditingBrief",
    "EditingKeyPoint",
    "EndingEnd",
    "EndingResult",
    "EditingPlan",
    "Entry",
    "EntryKind",
    "FinalVerdict",
    "Gap",
    "GapSource",
    "HandoverError",
    "HandoverResult",
    "LoopEnd",
    "LoopResult",
    "MessageError",
    "NegotiationCase",
    "NegotiationDecision",
    "NegotiationOutcome",
    "NegotiationResult",
    "NewPart",
    "Ordering",
    "OutlineChange",
    "OutlineChangeKind",
    "ParagraphTruths",
    "Part",
    "PartOrigin",
    "Pause",
    "PauseChoice",
    "Phase",
    "Proposal",
    "Question",
    "Reader",
    "ReaderFault",
    "ReaderQuestion",
    "ReaderReply",
    "ReaderRequest",
    "ReaderRequestKind",
    "ReaderVerdict",
    "RecordContents",
    "RecordError",
    "RecordWriter",
    "Redraft",
    "Replay",
    "ReplayError",
    "ReplayStep",
    "Rewrite",
    "RewriteCause",
    "Ruling",
    "RulingEffect",
    "RulingKind",
    "RunState",
    "Segment",
    "Selection",
    "StateError",
    "Tracing",
    "TruthText",
    "Verdict",
    "WriterRole",
    "WriterRoleFault",
    "WrittenSegment",
    "check_invariants",
    "final_verdict",
    "introduction",
    "fixed_choices",
    "negotiate",
    "editing_plan",
    "hand_over",
    "read_record",
    "reader_answer_from_dict",
    "render_article",
    "replay",
    "run_ending",
    "setup_and_negotiate",
    "setup_selection",
    "write_draft",
]
