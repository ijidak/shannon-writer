"""The persuasive writing flow: an adversarial way of writing in which a Writer model and a
simulated Reader model agree on a thesis, then build an article one segment at a time.

The design is ``system-design/persuasive-writing/persuasive-writing-flow-design-spec.pdf``.
``parameters`` holds the limits of a run (Table 3); ``messages`` the messages between the
Writer, the Reader and the Controller (Table 9); ``record`` the append-only record of a run
(Table 10, RC-1 to RC-5), whose entries ``docs/run-record.md`` lists. ``reader`` is the
simulated Reader (Table 6, RL-1, RL-2) and ``writer_role`` the doorway through which the flow asks
the Writer for anything (RL-3); both retry and record as PI-1 and PI-2 ask. ``fakes`` holds
scripted stand-ins for both, for tests.
"""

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
from shannon_writer.persuasive.writer_role import WriterRole, WriterRoleFault

__all__ = [
    "CONCLUSION",
    "RECORD_FILE",
    "TITLE",
    "Actor",
    "EditingBrief",
    "EditingKeyPoint",
    "Entry",
    "EntryKind",
    "MessageError",
    "NegotiationCase",
    "NegotiationDecision",
    "NewPart",
    "Ordering",
    "Part",
    "PartOrigin",
    "Pause",
    "PauseChoice",
    "Proposal",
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
    "Rewrite",
    "RewriteCause",
    "Ruling",
    "RulingKind",
    "Segment",
    "Selection",
    "TruthText",
    "Verdict",
    "WriterRole",
    "WriterRoleFault",
    "read_record",
    "reader_answer_from_dict",
]
