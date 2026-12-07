"""Where a writing project keeps its files.

The folder ``shannon`` is started in is the writing project. The three files the user reads
or edits sit at the top of it:

- ``brief.toml``: the brief.
- ``final.md``: the final text.
- ``report.md``: the report of the last run.

Everything else the program writes goes under ``.shannon/`` in that folder: the input history,
project settings and one folder per run, ``.shannon/runs/<date-and-time>/``.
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

    @classmethod
    def at(cls, folder: str | Path) -> Project:
        return cls(Path(folder).expanduser().resolve())

    @property
    def name(self) -> str:
        return self.root.name or str(self.root)

    @property
    def brief_path(self) -> Path:
        return self.root / "brief.toml"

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

    def new_run_dir(self, now: datetime | None = None) -> Path:
        """Create and return a fresh ``.shannon/runs/<date-and-time>/`` folder.

        Two runs started in the same second get ``-2``, ``-3`` and so on after the name.
        """
        stamp = (now or datetime.now()).strftime(RUN_DIR_FORMAT)
        self.runs_dir.mkdir(parents=True, exist_ok=True)
        candidate = self.runs_dir / stamp
        n = 2
        while True:
            try:
                candidate.mkdir()
                return candidate
            except FileExistsError:
                candidate = self.runs_dir / f"{stamp}-{n}"
                n += 1
