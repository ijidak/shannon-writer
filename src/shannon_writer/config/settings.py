"""The typed Settings object and ``load_settings()``, which builds it.

Order of precedence, lowest to highest: built-in defaults, the user file, the project file,
environment variables. Each setting is taken from the highest source that sets it. Every
problem is reported as a plain message that names the file (or environment variable) and the
setting.
"""

from __future__ import annotations

import difflib
import os
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from shannon_writer.config import defaults as d
from shannon_writer.config import paths
from shannon_writer.config.credentials import KeyLookup, find_key, permission_warning
from shannon_writer.config.errors import SettingsError
from shannon_writer.config.schema import (
    SPEC_BY_ENV,
    SPEC_BY_NAME,
    SPECS,
    TABLES,
    SettingSpec,
    coerce,
)

BUILT_IN = "built-in default"

NO_REVIEWER_WARNING = (
    "review.enabled is true ({source}), but no second writer is configured to do the "
    "reviewing, so runs go on without review. Set writers.secondary.provider (and a model), "
    "or turn review off."
)
"""Said when review is asked for but there is nobody to review with (ADR 0017)."""

ROLE_FALLBACK_NOTE = (
    "roles.{role} is 'secondary' ({source}), but no second writer is configured, so the primary "
    "writer plays the {player} instead. One model plays both the Writer and the Reader, as "
    "separate requests that share no context. Two different models test an article better: add "
    "a second writer with writers.secondary.provider."
)
"""Said when a persuasive role names a second writer that is not configured. It is a note a
persuasive run records, never a warning of ``load_settings`` (the outlined type does not use
these roles), and never an error: the run goes on with the primary writer."""

ONE_MODEL_NOTE = (
    "One model plays both the Writer and the Reader: {model} ({provider}). They are separate "
    "requests that share no context, but two different models test an article better (RL-4). "
    "Set roles.reader or roles.persuasive_writer, and writers.secondary, to use two."
)
"""Said when the Writer and the Reader of a persuasive run are the same model."""

# The roles of the persuasive type: with no second writer they use the primary one.
_FALLBACK_PLAYERS = {"persuasive_writer": "Writer", "reader": "Reader"}


@dataclass(frozen=True)
class ModelSetting:
    """One model and where its key comes from."""

    provider: str
    model: str
    key_env: str  # the NAME of the environment variable that holds the key, never the key


@dataclass(frozen=True)
class ScorerSetting:
    provider: str
    model: str
    key_env: str
    max_concurrency: int


@dataclass(frozen=True)
class Writers:
    primary: ModelSetting
    secondary: ModelSetting | None


@dataclass(frozen=True)
class Roles:
    """Which writer, "primary" or "secondary", does each job."""

    planner: str
    drafter: str
    stitcher: str
    humanizer: str
    reviewer: str
    persuasive_writer: str = "primary"
    reader: str = "secondary"


@dataclass(frozen=True)
class Review:
    enabled: bool
    stages: tuple[str, ...]
    rounds: int


@dataclass(frozen=True)
class Persuasive:
    """The limits of the persuasive flow (Table 3 of its specification)."""

    max_starts: int
    max_rounds: int
    answers_per_question: int
    pause_every: int
    max_revisions: int
    length: int
    accept_rate: float
    min_truths: int


@dataclass(frozen=True)
class Parameters:
    """The tuning values of the specification's Table 2."""

    eps_plan: float
    rho_open: float
    theta_lo: float
    theta_hi: float
    delta_lo: float
    delta_hi: float
    windows: tuple[int, ...]
    eps_d: float
    eps_gamma: float
    nu_max: int
    k_max: int
    r_max: int
    t_max: int
    r_exact: int
    eps_r: float
    eps_f: float


@dataclass(frozen=True)
class SettingsPaths:
    user_file: Path
    project_file: Path | None
    credentials_file: Path


@dataclass(frozen=True)
class Settings:
    writers: Writers
    scorer: ScorerSetting
    roles: Roles
    review: Review
    parameters: Parameters
    persuasive: Persuasive
    paths: SettingsPaths
    sources: Mapping[str, str] = field(repr=False)  # setting name -> where its value came from
    warnings: tuple[str, ...] = ()
    persuasive_notes: tuple[str, ...] = ()
    """What a persuasive run should say about who plays the Writer and the Reader. Kept apart
    from ``warnings`` so that a person who never writes persuasively never sees them."""
    environ: Mapping[str, str] = field(default_factory=dict, repr=False)

    def writer_for(self, role: str) -> ModelSetting:
        """The writing model that does ``role``, such as "drafter" or "reviewer"."""
        which = getattr(self.roles, role)
        writer = getattr(self.writers, which)
        assert writer is not None  # load_settings refuses a role that needs a missing writer
        return writer

    def persuasive_models(self) -> tuple[ModelSetting, ModelSetting]:
        """The models that play the Writer and the Reader of a persuasive run, in that order."""
        return self.writer_for("persuasive_writer"), self.writer_for("reader")

    def one_model_plays_both(self) -> bool:
        """True when the Writer and the Reader of a persuasive run are the same model."""
        writer, reader = self.persuasive_models()
        return (writer.provider, writer.model) == (reader.provider, reader.model)

    def value(self, name: str) -> Any:
        """The effective value of one setting by its dotted name, such as scorer.model."""
        if name not in SPEC_BY_NAME:
            raise KeyError(name)
        node: Any = self
        for part in name.split("."):
            node = getattr(node, part, None) if node is not None else None
        return node

    def source_of(self, name: str) -> str:
        return self.sources[name]

    def key_lookups(self) -> list[tuple[str, ModelSetting | ScorerSetting, KeyLookup]]:
        """Where each configured model's key was found. The keys themselves stay hidden."""
        wanted: list[tuple[str, ModelSetting | ScorerSetting]] = [
            ("writers.primary", self.writers.primary)
        ]
        if self.writers.secondary is not None:
            wanted.append(("writers.secondary", self.writers.secondary))
        if self.scorer.key_env not in {model.key_env for _, model in wanted}:
            wanted.append(("scorer", self.scorer))  # a key the writers do not already use
        return [
            (
                label,
                model,
                find_key(
                    model.key_env,
                    environ=self.environ,
                    credentials_file=self.paths.credentials_file,
                ),
            )
            for label, model in wanted
        ]

    def key_for(self, model: ModelSetting | ScorerSetting) -> KeyLookup:
        return find_key(
            model.key_env, environ=self.environ, credentials_file=self.paths.credentials_file
        )


# ---------------------------------------------------------------------------------------------
# Reading the layers


@dataclass
class _Layer:
    source: str  # "/path/config.toml" or "environment variable NAME", for messages
    values: dict[str, Any]


def _problem(source: str, name: str, reason: str) -> SettingsError:
    return SettingsError(f"{source}: setting '{name}' {reason}.")


def _unknown(source: str, name: str) -> SettingsError:
    near = difflib.get_close_matches(name, list(SPEC_BY_NAME), n=1, cutoff=0.7)
    hint = f" Did you mean '{near[0]}'?" if near else " Run 'shannon config show' to see them all."
    last = name.rsplit(".", 1)[-1].lower()
    if "key" in last and last != "key_env":
        hint = (
            " API keys do not go in settings files: set the key in an environment variable "
            "or in credentials.toml, and name that variable with key_env."
        )
    return SettingsError(f"{source}: unknown setting '{name}'.{hint}")


def _flatten(source: str, table: Mapping[str, Any], prefix: str = "") -> dict[str, Any]:
    flat: dict[str, Any] = {}
    for key, value in table.items():
        name = f"{prefix}{key}"
        if name in TABLES:
            if not isinstance(value, dict):
                raise SettingsError(
                    f"{source}: '{name}' must be a table, written as [{name}] on its own line."
                )
            flat.update(_flatten(source, value, f"{name}."))
        elif name in SPEC_BY_NAME:
            flat[name] = value
        elif isinstance(value, dict) and any(t == name or t.startswith(name + ".") for t in TABLES):
            flat.update(_flatten(source, value, f"{name}."))
        else:
            raise _unknown(source, name)
    return flat


def _file_layer(path: Path) -> _Layer:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as problem:
        raise SettingsError(f"{path}: cannot be read ({problem.__class__.__name__}).") from None
    return _layer_from_text(str(path), text)


def _layer_from_text(source: str, text: str) -> _Layer:
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as problem:
        raise SettingsError(f"{source}: not valid TOML ({problem}).") from None
    raw = _flatten(source, data)
    values = {}
    for name, value in raw.items():
        try:
            values[name] = coerce(SPEC_BY_NAME[name], value, from_text=False)
        except ValueError as reason:
            raise _problem(source, name, str(reason)) from None
    return _Layer(source, values)


def _environment_layers(environ: Mapping[str, str]) -> list[_Layer]:
    layers = []
    for env_var in sorted(SPEC_BY_ENV):
        raw = environ.get(env_var)
        if raw is None or not raw.strip():
            continue
        spec = SPEC_BY_ENV[env_var]
        try:
            value = coerce(spec, raw, from_text=True)
        except ValueError as reason:
            raise _problem(f"environment variable {env_var}", spec.name, str(reason)) from None
        layers.append(_Layer(f"environment variable {env_var}", {spec.name: value}))
    return layers


# ---------------------------------------------------------------------------------------------
# Building the typed object


def _build(layers: list[_Layer], file_paths: SettingsPaths, environ: Mapping[str, str]) -> Settings:
    value: dict[str, Any] = {}
    source: dict[str, str] = {}
    for layer in layers:
        for name, item in layer.values.items():
            value[name] = item
            source[name] = layer.source

    sources: dict[str, str] = {spec.name: BUILT_IN for spec in SPECS}
    sources.update(source)

    def pick(name: str, default: Any) -> Any:
        return value.get(name, default)

    def model_from(which: str) -> ModelSetting:
        prefix = f"writers.{which}"
        provider = pick(f"{prefix}.provider", d.DEFAULT_PROVIDER)
        defaults = d.PROVIDER_DEFAULTS[provider]
        return ModelSetting(
            provider,
            pick(f"{prefix}.model", defaults.writing_model),
            pick(f"{prefix}.key_env", defaults.key_env),
        )

    primary = model_from("primary")
    has_secondary = any(
        f"writers.secondary.{part}" in value for part in ("provider", "model", "key_env")
    )
    secondary = model_from("secondary") if has_secondary else None

    # The scorer. With no scorer settings it uses the primary writer's provider and key, and that
    # provider's default scoring model (small and fast), not the primary writer's own model.
    # Any of provider, model and key_env set in a file or variable overrides its part.
    scorer_provider = pick("scorer.provider", primary.provider)
    if "scorer.provider" not in value:
        sources["scorer.provider"] = "same as writers.primary.provider"
    if "scorer.model" in value:
        scorer_model = value["scorer.model"]
    else:
        scorer_model = d.PROVIDER_DEFAULTS[scorer_provider].scoring_model
        sources["scorer.model"] = f"default scoring model for {scorer_provider}"
    if "scorer.key_env" in value:
        scorer_key_env = value["scorer.key_env"]
    elif "scorer.provider" not in value:
        scorer_key_env = primary.key_env
        sources["scorer.key_env"] = "same as writers.primary.key_env"
    else:
        scorer_key_env = d.PROVIDER_DEFAULTS[scorer_provider].key_env
    scorer = ScorerSetting(
        scorer_provider,
        scorer_model,
        scorer_key_env,
        pick("scorer.max_concurrency", d.DEFAULT_SCORER_MAX_CONCURRENCY),
    )

    roles = {role: pick(f"roles.{role}", d.DEFAULT_ROLES[role]) for role in d.ROLE_NAMES}
    if secondary is None and "roles.reviewer" not in value:
        # With no second writer there is nothing to review with: the default reviewer role
        # falls back to the primary writer instead of making every one-writer setup an error.
        roles["reviewer"] = "primary"
        sources["roles.reviewer"] = "primary (no second writer configured)"
    persuasive_notes: list[str] = []
    for role, which in roles.items():
        if which == "secondary" and secondary is None and role in _FALLBACK_PLAYERS:
            # RL-4 only asks for two models, so one writer is no reason to stop: the primary
            # one plays the role, and a persuasive run says so.
            persuasive_notes.append(
                ROLE_FALLBACK_NOTE.format(
                    role=role, source=sources[f"roles.{role}"], player=_FALLBACK_PLAYERS[role]
                )
            )
            roles[role] = "primary"
            sources[f"roles.{role}"] = "primary (no second writer configured)"
        elif which == "secondary" and secondary is None:
            raise _problem(
                sources[f"roles.{role}"],
                f"roles.{role}",
                "is 'secondary', but no second writer is configured. Set "
                "writers.secondary.provider (and a model), or use 'primary'",
            )

    review = Review(
        enabled=pick("review.enabled", d.DEFAULT_REVIEW_ENABLED),
        stages=pick("review.stages", d.DEFAULT_REVIEW_STAGES),
        rounds=pick("review.rounds", d.DEFAULT_REVIEW_ROUNDS),
    )
    persuasive = Persuasive(
        **{k: pick(f"persuasive.{k}", v) for k, v in d.DEFAULT_PERSUASIVE.items()}
    )
    warnings = []
    if review.enabled and secondary is None:
        # Not an error (ADR 0017): a run goes on without review and says so plainly.
        warnings.append(NO_REVIEWER_WARNING.format(source=sources["review.enabled"]))

    parameters = Parameters(
        **{k: pick(f"parameters.{k}", v) for k, v in d.DEFAULT_PARAMETERS.items()}
    )
    _check_pair(
        parameters.theta_lo,
        parameters.theta_hi,
        "parameters.theta_lo",
        "parameters.theta_hi",
        sources,
    )
    _check_pair(
        parameters.delta_lo,
        parameters.delta_hi,
        "parameters.delta_lo",
        "parameters.delta_hi",
        sources,
    )

    caution = permission_warning(file_paths.credentials_file)
    if caution:
        warnings.append(caution)

    return Settings(
        writers=Writers(primary, secondary),
        scorer=scorer,
        roles=Roles(**roles),
        review=review,
        parameters=parameters,
        persuasive=persuasive,
        paths=file_paths,
        sources=sources,
        warnings=tuple(warnings),
        persuasive_notes=tuple(persuasive_notes),
        environ=dict(environ),
    )


def _check_pair(
    low: float, high: float, low_name: str, high_name: str, sources: dict[str, str]
) -> None:
    """Require low < high, blaming whichever of the two a file or variable set."""
    if low < high:
        return
    if sources[low_name] != BUILT_IN:
        raise _problem(
            sources[low_name],
            low_name,
            f"is {low:g}, but it must be less than {high_name} ({high:g})",
        )
    raise _problem(
        sources[high_name],
        high_name,
        f"is {high:g}, but it must be greater than {low_name} ({low:g})",
    )


def load_settings(
    *,
    user_file: Path | None = None,
    project_dir: Path | None = None,
    project_file: Path | None = None,
    environ: Mapping[str, str] | None = None,
    use_environment: bool = True,
    file_texts: Mapping[Path, str] | None = None,
) -> Settings:
    """Read every source and return the one typed Settings object.

    ``user_file`` is config.toml in the per-user folder unless given. ``project_dir`` is where
    the search for ``.shannon/config.toml`` starts (it also looks in the folders above); it
    defaults to the current folder; ``project_file`` names the project file outright instead.
    ``environ`` defaults to the real environment.

    Two options exist for ``shannon config set``, which checks an edit before saving it:
    ``file_texts`` supplies the text a file would have, in place of what is on disk, and
    ``use_environment=False`` leaves the environment variables out.
    """
    environ = os.environ if environ is None else environ
    texts = {path.resolve(): text for path, text in (file_texts or {}).items()}
    user_path = user_file if user_file is not None else paths.user_file(environ)
    project_path = (
        project_file if project_file is not None else paths.find_project_file(project_dir)
    )
    if project_path is not None and project_path.resolve() == user_path.resolve():
        project_path = None
    credentials = (
        paths.credentials_file(environ)
        if user_file is None
        else user_path.with_name(paths.CREDENTIALS_FILE_NAME)
    )
    file_paths = SettingsPaths(user_path, project_path, credentials)

    layers: list[_Layer] = []
    for path in (user_path, project_path):
        if path is None:
            continue
        if path.resolve() in texts:
            layers.append(_layer_from_text(str(path), texts[path.resolve()]))
        elif path.is_file():
            layers.append(_file_layer(path))
    if use_environment:
        layers.extend(_environment_layers(environ))
    return _build(layers, file_paths, environ)


def spec_for(name: str) -> SettingSpec:
    """The spec of a setting by name, or a SettingsError listing close names."""
    try:
        return SPEC_BY_NAME[name]
    except KeyError:
        near = difflib.get_close_matches(name, list(SPEC_BY_NAME), n=3, cutoff=0.5)
        hint = f" Did you mean {', '.join(near)}?" if near else ""
        raise SettingsError(
            f"There is no setting named '{name}'.{hint} Run 'shannon config show' to see them all."
        ) from None
