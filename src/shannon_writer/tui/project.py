"""Where a writing project keeps its files.

The folder ``shannon`` is started in is the writing project. The three files the user reads
or edits sit at the top of it:

- ``brief.toml``: the brief.
- ``final.md``: the final text.
- ``report.md``: the report of the last run.

Everything else the program writes goes under ``.shannon/`` in that folder: the input history,
project settings, briefs that ``/new`` set aside (``.shannon/briefs/``) and one folder per run,
``.shannon/runs/<date-and-time>/``. A run's folder holds the Controller's record, the scoring
model's answer cache (``scoring-cache.jsonl``), the draft (``draft.md``) when ``/draft`` wrote
one, and the record of an edit loop run on its own (``edit-loop/``).

``shannon run --brief FILE`` may name a brief that is somewhere else; ``brief_file`` holds it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

STATE_DIR_NAME = ".shannon"
RUN_DIR_FORMAT = "%Y-%m-%d_%H-%M-%S"


@dataclass(frozen=True)
class Project:
    """The paths of one writing project. Creating it touches nothing on disk."""

    root: Path
    brief_file: Path | None = None
    """The brief, when it is not ``brief.toml`` in the folder."""

    @classmethod
    def at(cls, folder: str | Path, brief_file: str | Path | None = None) -> Project:
        brief = None if brief_file is None else Path(brief_file).expanduser().resolve()
        return cls(Path(folder).expanduser().resolve(), brief)

    @property
    def name(self) -> str:
        return self.root.name or str(self.root)

    @property
    def brief_path(self) -> Path:
        return self.brief_file if self.brief_file is not None else self.root / "brief.toml"

    @property
    def final_path(self) -> Path:
        return self.root / "final.md"

    @property
    def report_path(self) -> Path:
        return self.root / "report.md"

    @property
    def state_dir(self) -> Path:
        return self.root / STATE_DIR_NAME

    @property
    def runs_dir(self) -> Path:
        return self.state_dir / "runs"

    @property
    def history_path(self) -> Path:
        return self.state_dir / "history"

    @property
    def old_briefs_dir(self) -> Path:
        """Where ``/new`` puts the brief of the piece before, so it is never overwritten."""
        return self.state_dir / "briefs"

    def new_run_dir(self, now: datetime | None = None) -> Path:
        """Create and return a fresh ``.shannon/runs/<date-and-time>/`` folder.

        Two runs started in the same second get ``-2``, ``-3`` and so on after the name.
        """
        stamp = (now or datetime.now()).strftime(RUN_DIR_FORMAT)
        return fresh_dir(self.runs_dir, stamp)

    def set_brief_aside(self, now: datetime | None = None) -> Path | None:
        """Move the brief into ``.shannon/briefs/`` under a dated name; return where it went.

        Returns ``None`` when there is no brief file to move.
        """
        if not self.brief_path.is_file():
            return None
        stamp = (now or datetime.now()).strftime(RUN_DIR_FORMAT)
        self.old_briefs_dir.mkdir(parents=True, exist_ok=True)
        target = self.old_briefs_dir / f"{stamp}-brief.toml"
        n = 2
        while target.exists():
            target = self.old_briefs_dir / f"{stamp}-{n}-brief.toml"
            n += 1
        self.brief_path.replace(target)
        return target


def fresh_dir(parent: Path, name: str) -> Path:
    """Create and return ``parent/name``, or ``name-2``, ``name-3``... if that already exists."""
    parent.mkdir(parents=True, exist_ok=True)
    candidate = parent / name
    n = 2
    while True:
        try:
            candidate.mkdir()
            return candidate
        except FileExistsError:
            candidate = parent / f"{name}-{n}"
            n += 1
