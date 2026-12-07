"""/config and /model: the settings seen from inside the harness.

/config shows every setting, its value and where the value came from, then whether each key was
found. /model shows the three model slots and the reviewer; ``/model <slot> [<provider>]
<model>`` changes one in the user's config.toml. Both read the settings fresh each time, from the
project's folder.
"""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

from shannon_writer.config import defaults as d
from shannon_writer.config import paths
from shannon_writer.config.errors import SettingsError
from shannon_writer.config.schema import SPECS, format_value
from shannon_writer.config.settings import Settings, load_settings
from shannon_writer.setup.configfile import apply_updates, save_settings_file
from shannon_writer.tui.session import ModelNames

if TYPE_CHECKING:
    from shannon_writer.tui.session import Session

SLOTS = {
    "primary": "primary writer",
    "secondary": "secondary writer",
    "scorer": "scoring model",
}
SLOT_ALIASES = {"scoring": "scorer", "score": "scorer", "primary-writer": "primary"}
MODEL_USAGE = (
    "Usage: /model <slot> <model>  or  /model <slot> <provider> <model>\n"
    "Slots: primary, secondary, scorer. Providers: " + ", ".join(d.PROVIDERS) + ".\n"
    "Example: /model scorer google/gemini-3.5-flash-lite"
)


def load_for(session: Session) -> Settings:
    return load_settings(project_dir=session.project.root)


def model_names(settings: Settings) -> ModelNames:
    """The names the status line shows, from the settings."""
    secondary = settings.writers.secondary
    return ModelNames(
        primary=settings.writers.primary.model,
        secondary=secondary.model if secondary is not None else None,
        scorer=settings.scorer.model,
    )


def refresh_models(session: Session) -> Settings | None:
    """Reload the settings into ``session.models``. Reports a problem and returns None."""
    try:
        settings = load_for(session)
    except SettingsError as problem:
        session.output.write(f"The settings do not load: {problem}")
        return None
    session.models = model_names(settings)
    return settings


def config_command(session: Session, args: str) -> None:
    settings = refresh_models(session)
    if settings is None:
        return
    session.output.table(
        ["Setting", "Value", "From"],
        [(s.name, format_value(settings.value(s.name)), settings.source_of(s.name)) for s in SPECS],
        title="Settings",
    )
    _key_table(session, settings)
    project = settings.paths.project_file
    session.output.write(
        f"User settings: {settings.paths.user_file}. "
        f"Project settings: {project if project else 'none'}. "
        "Change one with /model, or with 'shannon config set' outside the harness."
    )
    for warning in settings.warnings:
        session.output.write(f"Warning: {warning}")


def _key_table(session: Session, settings: Settings) -> None:
    rows = []
    try:
        lookups = settings.key_lookups()
    except SettingsError as problem:
        session.output.write(f"Could not check the keys: {problem}")
        return
    for label, model, lookup in lookups:
        rows.append((label, model.provider, model.key_env, lookup.describe()))
    session.output.table(
        ["For", "Provider", "Variable", "Key (never shown)"], rows, title="API keys"
    )


def _slot_rows(settings: Settings) -> list[tuple[str, str, str, str]]:
    rows = []
    secondary = settings.writers.secondary
    slots = [
        ("primary", settings.writers.primary),
        ("secondary", secondary),
        ("scorer", settings.scorer),
    ]
    for slot, model in slots:
        if model is None:
            rows.append((SLOTS[slot], "-", "not set", "-"))
            continue
        lookup = settings.key_for(model)
        rows.append((SLOTS[slot], model.provider, model.model, lookup.describe()))
    return rows


def model_command(session: Session, args: str) -> None:
    words = args.split()
    if not words:
        settings = refresh_models(session)
        if settings is not None:
            _show_slots(session, settings)
        return
    slot = SLOT_ALIASES.get(words[0].lower(), words[0].lower())
    if slot not in SLOTS or len(words) not in (2, 3):
        session.output.write(MODEL_USAGE)
        return
    provider = words[1].lower() if len(words) == 3 else None
    model = words[-1]
    if provider is not None and provider not in d.PROVIDERS:
        session.output.write(f"Unknown provider '{words[1]}'.\n{MODEL_USAGE}")
        return
    try:
        target = _change(session, slot, provider, model)
    except SettingsError as problem:
        session.output.write(f"Not changed: {problem}")
        return
    settings = refresh_models(session)
    session.output.write(f"Set the {SLOTS[slot]} to {model} in {target}.")
    if settings is None:
        return
    _show_slots(session, settings)
    _warn_overrides(session, settings, slot)


def review_status(settings: Settings, enabled: bool | None = None) -> str:
    """One line on review by the second writer (ADR 0017): who reviews, where, or why not.

    ``enabled`` overrides ``review.enabled`` (``shannon run --review`` / ``--no-review``).
    """
    on = settings.review.enabled if enabled is None else enabled
    secondary = settings.writers.secondary
    if secondary is None:
        if on:
            return (
                "Reviewer: none. Review is on, but no second writer is configured, so runs go "
                "on without review. Add one with /model secondary <provider> <model>."
            )
        return "Reviewer: none (review needs a second writer: /model secondary <provider> <model>)."
    slot = settings.roles.reviewer
    model = getattr(settings.writers, slot) or secondary
    who = f"the {SLOTS.get(slot, slot)}, {model.model} ({model.provider})"
    if not on:
        return (
            f"Reviewer: {who}. Review is off; turn it on with "
            "'shannon config set review.enabled true' or 'shannon run --review'."
        )
    stages = ", ".join(settings.review.stages) or "no stage"
    rounds = settings.review.rounds
    return f"Reviewer: {who}. Review is on at {stages}, {rounds} round(s) per stage."


def _show_slots(session: Session, settings: Settings) -> None:
    session.output.table(
        ["Slot", "Provider", "Model", "Key (never shown)"], _slot_rows(settings), title="Models"
    )
    session.output.write(review_status(settings, session.review))
    session.output.write("Change one with /model <slot> [<provider>] <model>.")


def _change(session: Session, slot: str, provider: str | None, model: str) -> str:
    """Write the change to the user file and return its path."""
    current = load_for(session)
    target = paths.user_file()
    updates: dict[str, object] = {}
    if slot in ("primary", "secondary"):
        prefix = f"writers.{slot}"
        existing = getattr(current.writers, slot)
        if provider is None and existing is None:
            provider = current.writers.primary.provider  # a new second writer: same provider
        if provider is not None:
            updates[f"{prefix}.provider"] = provider
            updates[f"{prefix}.key_env"] = d.PROVIDER_DEFAULTS[provider].key_env
        updates[f"{prefix}.model"] = model
    else:
        if provider is not None:
            primary = current.writers.primary
            updates["scorer.provider"] = provider
            updates["scorer.key_env"] = (
                primary.key_env
                if provider == primary.provider
                else d.PROVIDER_DEFAULTS[provider].key_env
            )
        updates["scorer.model"] = model
    existing_text = target.read_text(encoding="utf-8") if target.is_file() else ""
    text = apply_updates(existing_text, updates, source=str(target))
    save_settings_file(target, text, os.environ)
    return str(target)


def _warn_overrides(session: Session, settings: Settings, slot: str) -> None:
    name = "scorer.model" if slot == "scorer" else f"writers.{slot}.model"
    source = settings.source_of(name)
    if source != str(paths.user_file()):
        session.output.write(
            f"Note: {name} still comes from {source}, which wins over the user file."
        )
    model = settings.scorer if slot == "scorer" else getattr(settings.writers, slot)
    if model is not None and not settings.key_for(model).found:
        session.output.write(
            f"No key found for {model.provider}: set {model.key_env} or run 'shannon setup'."
        )


HANDLERS = {
    "config": config_command,
    "model": model_command,
}
