"""``shannon doctor``: is every configured model reachable?

One line per configured model: the slot (primary writer, secondary writer, scoring model), the
provider, the model, whether its key was found (and where), whether one tiny request succeeded,
and how long it took. Then a hint for each failure. The exit code is 1 if anything failed. No
key is ever printed.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from shannon_writer.config.errors import SettingsError
from shannon_writer.config.settings import ModelSetting, ScorerSetting, Settings, load_settings
from shannon_writer.setup.probe import Clients, failure_hint, probe

OK = "ok"
FAILED = "FAILED"
SKIPPED = "skipped"


@dataclass(frozen=True)
class SlotReport:
    slot: str  # "primary writer", "secondary writer", "scoring model"
    provider: str
    model: str
    key_env: str
    key_where: str | None  # None when the key was not found
    request: str  # OK, FAILED or SKIPPED
    seconds: float | None
    problem: str = ""  # why it failed, never containing the key
    hint: str = ""

    @property
    def ok(self) -> bool:
        return self.key_where is not None and self.request != FAILED


def configured_slots(settings: Settings) -> list[tuple[str, ModelSetting | ScorerSetting]]:
    slots: list[tuple[str, ModelSetting | ScorerSetting]] = [
        ("primary writer", settings.writers.primary)
    ]
    if settings.writers.secondary is not None:
        slots.append(("secondary writer", settings.writers.secondary))
    slots.append(("scoring model", settings.scorer))
    return slots


def check_settings(
    settings: Settings, clients: Clients | None = None, *, offline: bool = False
) -> list[SlotReport]:
    """Look up each model's key and, unless ``offline``, send it one tiny request."""
    clients = clients or Clients()
    reports = []
    for slot, model in configured_slots(settings):
        lookup = settings.key_for(model)
        where = lookup.where
        if where == str(settings.paths.credentials_file):
            where = "credentials.toml"  # its full path is printed above the table
        common = dict(slot=slot, provider=model.provider, model=model.model, key_env=model.key_env)
        if not lookup.found or not lookup.value:
            reports.append(
                SlotReport(
                    **common,
                    key_where=None,
                    request=SKIPPED,
                    seconds=None,
                    problem=f"no key: {model.key_env} is not set",
                    hint=(
                        f"Set {model.key_env}, add it to {settings.paths.credentials_file}, "
                        "or run 'shannon setup'."
                    ),
                )
            )
            continue
        if offline:
            reports.append(SlotReport(**common, key_where=where, request=SKIPPED, seconds=None))
            continue
        result = probe(clients, model.provider, model.model, lookup.value)
        reports.append(
            SlotReport(
                **common,
                key_where=where,
                request=OK if result.ok else FAILED,
                seconds=result.seconds,
                problem="" if result.ok else result.message,
                hint="" if result.ok else failure_hint(result.error),
            )
        )
    return reports


def persuasive_lines(settings: Settings) -> list[str]:
    """Which model plays the Writer and which the Reader of the persuasive type, and a warning
    when it is the same model (RL-4). Nothing here sends a request."""
    writer, reader = settings.persuasive_models()
    lines = [
        "",
        "Persuasive type:",
        f"  Writer  (roles.persuasive_writer = {settings.roles.persuasive_writer}): "
        f"{writer.model} ({writer.provider})",
        f"  Reader  (roles.reader = {settings.roles.reader}): {reader.model} ({reader.provider})",
    ]
    if settings.one_model_plays_both():
        lines.append(
            "Warning: the same model plays both the Writer and the Reader. They are separate "
            "requests that share no context, but two different models test an article better."
        )
        for note in settings.persuasive_notes:
            lines.append(f"  {note}")
        if settings.writers.secondary is None:
            lines.append("  To use two, set writers.secondary.provider (or run 'shannon setup').")
    return lines


def _key_text(report: SlotReport) -> str:
    return f"found in {report.key_where}" if report.key_where else f"NOT FOUND ({report.key_env})"


def format_reports(reports: list[SlotReport]) -> list[str]:
    """The table and the problems, as lines of text."""
    header = ("Slot", "Provider", "Model", "Key", "Request", "Time")
    rows = [
        (
            r.slot,
            r.provider,
            r.model,
            _key_text(r),
            r.request,
            f"{r.seconds:.2f} s" if r.seconds is not None else "-",
        )
        for r in reports
    ]
    widths = [max(len(row[i]) for row in (header, *rows)) for i in range(len(header))]

    def line(cells: tuple[str, ...]) -> str:
        return "  ".join(cell.ljust(width) for cell, width in zip(cells, widths, strict=True))

    lines = [line(header).rstrip()]
    lines += [line(row).rstrip() for row in rows]
    failed = [r for r in reports if not r.ok]
    lines.append("")
    if failed:
        lines.append("Problems:")
        for r in failed:
            lines.append(f"  {r.slot}: {r.problem}.")
            if r.hint:
                lines.append(f"    {r.hint}")
        lines.append(f"{len(failed)} of {len(reports)} models failed.")
    elif all(r.request == OK for r in reports):
        lines.append(f"All {len(reports)} models answered.")
    else:
        lines.append(f"All {len(reports)} keys were found. No requests were sent (--offline).")
    return lines


def run_doctor(
    *,
    clients: Clients | None = None,
    environ: Mapping[str, str] | None = None,
    offline: bool = False,
    out: Callable[[str], None] = print,
    err: Callable[[str], None] | None = None,
) -> int:
    """Print the report. Returns 0 when every model works, 1 otherwise."""
    environ = os.environ if environ is None else environ
    err = err or out
    try:
        settings = load_settings(environ=environ)
    except SettingsError as problem:
        err(f"shannon doctor: the settings do not load: {problem}")
        return 1
    out("Shannon doctor")
    user = settings.paths.user_file
    out(f"Settings:    {user}" + ("" if user.is_file() else " (not created yet)"))
    if settings.paths.project_file is not None:
        out(f"Project:     {settings.paths.project_file}")
    out(f"Credentials: {settings.paths.credentials_file}")
    if not user.is_file() and settings.paths.project_file is None:
        out("No settings file yet, so the built-in defaults are checked. Run 'shannon setup'.")
    for warning in settings.warnings:
        out(f"Warning: {warning}")
    out("")
    try:
        reports = check_settings(settings, clients, offline=offline)
    except SettingsError as problem:  # an unreadable credentials file
        err(f"shannon doctor: {problem}")
        return 1
    for text in format_reports(reports):
        out(text)
    for text in persuasive_lines(settings):
        out(text)
    return 0 if all(r.ok for r in reports) else 1
