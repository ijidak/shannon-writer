"""``shannon setup``: from nothing to working models, with the user's own API keys.

The questions, in order:

1. The route: OpenRouter (recommended: one key reaches Claude, Gemini and open models hosted by
   Cerebras) or the user's own provider keys (Anthropic, Google or Cerebras directly).
2. The key: a key already found in the environment or credentials.toml, a key typed with hidden
   input, or the name of an environment variable that holds one. One tiny request checks it.
3. The primary writing model. On OpenRouter the list comes from OpenRouter and filters as you
   type.
4. An optional second writing model from a different provider, so one can review the other.
5. The scoring model: the provider's default scoring model, another model, another provider, or
   the primary writer itself.

Then it writes config.toml (only the model settings change; other settings and comments stay)
and stores typed-in keys in the owner-only credentials.toml. Each answer can also come from
``SetupOptions`` (the command-line flags); with ``yes`` every question not answered by a flag takes
its default and nothing is asked.
"""

from __future__ import annotations

import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from shannon_writer.config import defaults as d
from shannon_writer.config import paths
from shannon_writer.config.credentials import find_key, store_key
from shannon_writer.config.errors import SettingsError
from shannon_writer.config.schema import ENV_NAME_PATTERN, SPEC_BY_ENV
from shannon_writer.config.settings import load_settings
from shannon_writer.models import InsufficientCreditError
from shannon_writer.setup.asker import Asker
from shannon_writer.setup.configfile import apply_updates, check_loads, save_settings_file
from shannon_writer.setup.probe import Clients, ProbeResult, probe

OPENROUTER = "openrouter"
OWN_PROVIDERS: tuple[str, ...] = tuple(p for p in d.PROVIDERS if p != OPENROUTER)
PROVIDER_LABELS = {
    "openrouter": "OpenRouter",
    "anthropic": "Anthropic",
    "google": "Google (Gemini)",
    "cerebras": "Cerebras",
}
SCORER_EXPLANATION = (
    "Scoring makes hundreds of small requests per piece, so a small, fast model works best."
)
SECONDARY_QUESTION = (
    "Add a second writing model from a different provider, so one can review the other? (optional)"
)
NEW_FILE_HEADER = (
    "# Shannon Writer settings, written by `shannon setup`.\n"
    "# API keys are never kept here: they are in credentials.toml beside this file, or in the\n"
    "# environment variables that each key_env names. `shannon config show` lists every setting.\n"
)
MATCHES_SHOWN = 15


class SetupError(Exception):
    """Setup cannot go on: a flag names something that does not work, or a check failed."""


@dataclass
class SetupOptions:
    """Answers given up front (the command-line flags). ``None`` means "ask" (or, with
    ``yes``, "take the default")."""

    route: str | None = None  # "openrouter" or "own"
    provider: str | None = None
    key_env: str | None = None
    model: str | None = None
    secondary: bool | None = None
    secondary_provider: str | None = None
    secondary_model: str | None = None
    secondary_key_env: str | None = None
    scorer_same_as_primary: bool = False
    scorer_provider: str | None = None
    scorer_model: str | None = None
    scorer_key_env: str | None = None
    store_keys: bool = False  # copy keys named by --*key-env into credentials.toml
    check: bool = True  # make the tiny requests
    yes: bool = False


@dataclass(frozen=True)
class KeyChoice:
    """Where one provider's key comes from. ``value`` is the key: never print it."""

    key_env: str
    value: str = field(repr=False)
    store: bool  # save it in credentials.toml under key_env
    where: str  # for messages: "environment variable X", the credentials path, or "typed in"


@dataclass(frozen=True)
class ModelChoice:
    provider: str
    model: str
    key: KeyChoice


@dataclass(frozen=True)
class ScorerChoice:
    kind: str  # "default", "model" (another model, same provider), "provider", or "same"
    model: ModelChoice


@dataclass(frozen=True)
class SetupResult:
    config_file: Path
    credentials_file: Path | None  # None when no key was stored
    primary: ModelChoice
    secondary: ModelChoice | None
    scorer: ScorerChoice
    notes: tuple[str, ...] = ()


def maker(model: str) -> str:
    """The maker part of an OpenRouter model id ("google/gemini-x" -> "google")."""
    return model.split("/", 1)[0] if "/" in model else ""


def filter_models(ids: Sequence[str], query: str) -> list[str]:
    """Model ids that contain every word of ``query`` (case ignored), shortest first."""
    words = query.lower().replace("/", " ").split()
    found = [i for i in ids if all(w in i.lower() for w in words)]
    return sorted(found, key=lambda i: (len(i), i))


def needs_setup(environ: Mapping[str, str] | None = None, start: Path | None = None) -> bool:
    """True when nothing is configured: no user file, no project file, no SHANNON_ setting
    variables. Starting ``shannon`` then runs setup first."""
    environ = os.environ if environ is None else environ
    if paths.user_file(environ).is_file() or paths.find_project_file(start) is not None:
        return False
    return not any(environ.get(name, "").strip() for name in SPEC_BY_ENV)


class SetupWizard:
    """One run of the setup questions. See the module docstring."""

    def __init__(
        self,
        asker: Asker,
        options: SetupOptions | None = None,
        *,
        clients: Clients | None = None,
        environ: Mapping[str, str] | None = None,
    ) -> None:
        self.asker = asker
        self.options = options or SetupOptions()
        self.clients = clients or Clients()
        self.environ = os.environ if environ is None else environ
        self.config_file = paths.user_file(self.environ)
        self.credentials_file = paths.credentials_file(self.environ)
        self.keys: dict[str, KeyChoice] = {}  # by provider, so a provider's key is asked once
        self.notes: list[str] = []
        self._catalogue_ids: list[str] | None = None

    # Small question helpers -----------------------------------------------------------------

    def _say(self, text: str = "") -> None:
        self.asker.say(text)

    def _choose(self, question: str, options: Sequence[tuple[str, str]], default: str) -> str:
        """A numbered choice. Returns the chosen option's value."""
        self._say(question)
        values = [value for value, _ in options]
        for number, (value, label) in enumerate(options, 1):
            mark = "  (default)" if value == default else ""
            self._say(f"  {number}. {label}{mark}")
        default_number = values.index(default) + 1
        while True:
            answer = self.asker.ask(f"Choose 1-{len(options)} [{default_number}]: ").strip()
            if not answer:
                return default
            if answer.isdigit() and 1 <= int(answer) <= len(options):
                return values[int(answer) - 1]
            if answer.lower() in values:
                return answer.lower()
            self._say(f"Please type a number from 1 to {len(options)}.")

    def _confirm(self, question: str, default: bool) -> bool:
        hint = "[Y/n]" if default else "[y/N]"
        while True:
            answer = self.asker.ask(f"{question} {hint} ").strip().lower()
            if not answer:
                return default
            if answer in {"y", "yes"}:
                return True
            if answer in {"n", "no"}:
                return False
            self._say("Please answer y or n.")

    # The steps ------------------------------------------------------------------------------

    def run(self) -> SetupResult:
        o = self.options
        self._say("Shannon Writer setup")
        self._say("Choose the models that write and score, and give their API keys.")
        if self.config_file.is_file():
            self._say(
                f"Settings already exist in {self.config_file}. Setup replaces the model "
                "settings there and leaves the others alone."
            )
            if not o.yes and not self._confirm("Go on?", True):
                raise SetupError("Setup stopped. Nothing was changed.")
        self._say()

        primary = self._primary()
        self._say()
        secondary = self._secondary(primary)
        self._say()
        scorer = self._scorer(primary)
        self._say()
        return self._write(primary, secondary, scorer)

    def _route(self) -> str:
        o = self.options
        if o.provider:
            return OPENROUTER if o.provider == OPENROUTER else "own"
        if o.route:
            return o.route
        if o.yes:
            return OPENROUTER
        return self._choose(
            "How do you want to reach the models?",
            [
                (
                    OPENROUTER,
                    "Use OpenRouter (recommended). One key reaches Claude models, Gemini models "
                    "and open models hosted by Cerebras.",
                ),
                ("own", "Use my own provider keys. Anthropic, Google or Cerebras directly."),
            ],
            OPENROUTER,
        )

    def _found_key_provider(self, candidates: Sequence[str]) -> str | None:
        for provider in candidates:
            if find_key(
                d.PROVIDER_DEFAULTS[provider].key_env,
                environ=self.environ,
                credentials_file=self.credentials_file,
            ).found:
                return provider
        return None

    def _primary(self) -> ModelChoice:
        o = self.options
        route = self._route()
        if route == OPENROUTER:
            provider = OPENROUTER
        elif o.provider:
            provider = o.provider
        else:
            default = self._found_key_provider(OWN_PROVIDERS) or OWN_PROVIDERS[0]
            if o.yes:
                provider = default
            else:
                provider = self._choose(
                    "Which provider for the primary writer?",
                    [(p, PROVIDER_LABELS[p]) for p in OWN_PROVIDERS],
                    default,
                )
        key = self._key(provider, o.key_env)
        default_model = d.PROVIDER_DEFAULTS[provider].writing_model
        return self._writing_model("Primary writer", provider, key, o.model, default_model)

    def _secondary(self, primary: ModelChoice) -> ModelChoice | None:
        o = self.options
        wanted = o.secondary
        if o.secondary_provider or o.secondary_model:
            wanted = True
        if wanted is None:
            wanted = False if o.yes else self._confirm(SECONDARY_QUESTION, False)
        if not wanted:
            return None

        if o.secondary_provider:
            provider = o.secondary_provider
        else:
            if primary.provider == OPENROUTER:
                default = OPENROUTER
            else:
                others = [p for p in OWN_PROVIDERS if p != primary.provider]
                default = self._found_key_provider(others) or others[0]
            if o.yes or o.secondary_model:
                provider = default
            else:
                provider = self._choose(
                    "Which provider for the second writer?",
                    [(p, PROVIDER_LABELS[p]) for p in d.PROVIDERS],
                    default,
                )
        key = self._key(provider, o.secondary_key_env)
        if provider == OPENROUTER:
            primary_maker = maker(primary.model) if primary.provider == OPENROUTER else ""
            default_model = next(
                (m for m in d.OPENROUTER_SECOND_WRITER_MODELS if maker(m) != primary_maker),
                d.OPENROUTER_SECOND_WRITER_MODELS[0],
            )
        else:
            default_model = d.PROVIDER_DEFAULTS[provider].writing_model
        choice = self._writing_model(
            "Second writer", provider, key, o.secondary_model, default_model
        )
        if self._same_maker(primary, choice):
            note = (
                f"The second writer ({choice.model}) comes from the same maker as the primary "
                f"writer ({primary.model}). A review is worth more from a different one."
            )
            self._say(note)
            self.notes.append(note)
        return choice

    @staticmethod
    def _same_maker(a: ModelChoice, b: ModelChoice) -> bool:
        def who(choice: ModelChoice) -> str:
            if choice.provider == OPENROUTER:
                return maker(choice.model)
            return {"google": "google", "anthropic": "anthropic"}.get(choice.provider, "")

        return bool(who(a)) and who(a) == who(b)

    def _scorer(self, primary: ModelChoice) -> ScorerChoice:
        o = self.options
        self._say("The scoring model")
        self._say(SCORER_EXPLANATION)
        default_model = d.PROVIDER_DEFAULTS[primary.provider].scoring_model
        if o.scorer_same_as_primary:
            return ScorerChoice("same", primary)
        if o.scorer_provider or o.scorer_model or o.scorer_key_env:
            provider = o.scorer_provider or primary.provider
            key = self._key(provider, o.scorer_key_env)
            model = o.scorer_model or d.PROVIDER_DEFAULTS[provider].scoring_model
            choice = self._scoring_model(provider, key, model, from_flag=True)
            if provider != primary.provider or key.key_env != primary.key.key_env:
                return ScorerChoice("provider", choice)
            return ScorerChoice("default" if model == default_model else "model", choice)
        if o.yes:
            return ScorerChoice(
                "default", self._scoring_model(primary.provider, primary.key, default_model, True)
            )

        label = PROVIDER_LABELS[primary.provider]
        kind = self._choose(
            "Which model should score?",
            [
                ("default", f"{default_model} on {label} (recommended)"),
                ("model", f"Another {label} model"),
                ("provider", "A model from a different provider"),
                ("same", f"Same as the primary writer ({primary.model})"),
            ],
            "default",
        )
        if kind == "same":
            return ScorerChoice("same", primary)
        if kind == "default":
            try:
                return ScorerChoice(
                    "default",
                    self._scoring_model(primary.provider, primary.key, default_model, False),
                )
            except _AskAgain:
                kind = "model"  # the default did not answer: ask for another model
        if kind == "model":
            provider, key = primary.provider, primary.key
        else:
            provider = self._choose(
                "Which provider for the scoring model?",
                [(p, PROVIDER_LABELS[p]) for p in d.PROVIDERS if p != primary.provider],
                next(p for p in d.PROVIDERS if p != primary.provider),
            )
            key = self._key(provider, None)
        model = self._pick_model(
            "Scoring", provider, key, d.PROVIDER_DEFAULTS[provider].scoring_model
        )
        if kind == "model" and model.model == default_model:
            kind = "default"
        return ScorerChoice(kind, model)

    # Keys -----------------------------------------------------------------------------------

    def _key(self, provider: str, key_env: str | None) -> KeyChoice:
        """The key for ``provider``: from a flag, a key already found, or asked for; checked."""
        label = PROVIDER_LABELS[provider]
        if provider in self.keys and not key_env:
            return self.keys[provider]
        o = self.options
        usual = d.PROVIDER_DEFAULTS[provider].key_env

        if key_env:
            if not ENV_NAME_PATTERN.fullmatch(key_env):
                raise SetupError(
                    "A key variable's name must be in capitals, such as OPENROUTER_API_KEY."
                )
            lookup = find_key(key_env, environ=self.environ, credentials_file=self.credentials_file)
            if not lookup.found or not lookup.value:
                raise SetupError(
                    f"No {label} key found in environment variable {key_env} "
                    f"(or in {self.credentials_file})."
                )
            from_env = lookup.where == f"environment variable {key_env}"
            choice = KeyChoice(key_env, lookup.value, o.store_keys and from_env, lookup.where or "")
            self._check_key(provider, choice, interactive=False)
            self.keys[provider] = choice
            return choice

        lookup = find_key(usual, environ=self.environ, credentials_file=self.credentials_file)
        if lookup.found and lookup.value:
            if o.yes or self._confirm(f"Found a key for {label} in {lookup.where}. Use it?", True):
                from_env = lookup.where == f"environment variable {usual}"
                choice = KeyChoice(usual, lookup.value, o.store_keys and from_env, lookup.where)
                if self._check_key(provider, choice, interactive=not o.yes):
                    self.keys[provider] = choice
                    return choice
        if o.yes:
            raise SetupError(
                f"No working {label} key. Set {usual}, or pass --key-env with the name of a "
                "variable that holds it."
            )

        while True:
            answer = self.asker.ask_secret(
                f"Paste your {label} API key (it will not be shown), or type the name of an "
                "environment variable that holds it: "
            ).strip()
            if not answer:
                self._say("Nothing was entered.")
                continue
            if ENV_NAME_PATTERN.fullmatch(answer):
                value = self.environ.get(answer, "").strip()
                if not value:
                    self._say(f"No environment variable named {answer} is set.")
                    continue
                choice = KeyChoice(answer, value, False, f"environment variable {answer}")
            else:
                name = usual
                if self.environ.get(usual, "").strip():
                    # The environment wins over credentials.toml, so a key stored under the
                    # same name would never be used. Store it under a name of its own.
                    name = f"SHANNON_{provider.upper()}_API_KEY"
                    self._say(
                        f"{usual} is set in your environment and would win over a stored key, "
                        f"so this key is stored as {name}."
                    )
                choice = KeyChoice(name, answer, True, "typed in")
            if self._check_key(provider, choice, interactive=True):
                self.keys[provider] = choice
                return choice

    def _check_key(self, provider: str, key: KeyChoice, *, interactive: bool) -> bool:
        """One tiny request with the provider's default scoring model. True to accept the key."""
        if not self.options.check:
            return True
        model = d.PROVIDER_DEFAULTS[provider].scoring_model
        label = PROVIDER_LABELS[provider]
        while True:
            self._say(f"Checking the {label} key with one tiny request...")
            result = probe(self.clients, provider, model, key.value)
            if result.ok or result.unknown_model:
                # An unknown model name means the provider accepted the key before looking
                # further.
                self._say("The key works.")
                return True
            if result.temporary:
                action = self._temporary(result, f"the {label} key", interactive, "another key")
                if action == "retry":
                    continue
                return action == "keep"
            return self._handle_failure(result, interactive, what="key")

    def _temporary(self, result: ProbeResult, subject: str, interactive: bool, other: str) -> str:
        """A busy, rate-limited or unreachable provider: warn, and keep unless told otherwise.

        Returns "keep", "retry" or "other".
        """
        warning = (
            f"Could not check {subject} just now ({result.short_reason}). "
            "Keeping it; run 'shannon doctor' later."
        )
        if not interactive:
            self._say(warning)
            self.notes.append(warning)
            return "keep"
        self._say(f"Could not check {subject} just now ({result.short_reason}).")
        action = self._choose(
            "What now?",
            [
                ("keep", "Keep it and check later with 'shannon doctor'"),
                ("retry", "Try the check again"),
                ("other", f"Choose {other}"),
            ],
            "keep",
        )
        if action == "keep":
            self.notes.append(warning)
        return action

    def _handle_failure(self, result: ProbeResult, interactive: bool, *, what: str) -> bool:
        """A failure that is not temporary. True to keep the choice anyway."""
        self._say(f"That did not work: {result.message}.")
        if not interactive:
            raise SetupError(f"The {what} check failed: {result.message}.")
        if (
            result.key_refused
            or result.unknown_model
            or isinstance(result.error, InsufficientCreditError)
        ):
            return False  # these block: ask again
        return self._confirm(f"Keep this {what} anyway?", False)

    # Models ---------------------------------------------------------------------------------

    def _writing_model(
        self, slot: str, provider: str, key: KeyChoice, flag: str | None, default: str
    ) -> ModelChoice:
        if flag or self.options.yes:
            model = flag or default
            self._say(f"{slot}: {model} on {PROVIDER_LABELS[provider]}.")
            return self._check_model(provider, key, model, interactive=False)
        return self._pick_model(slot, provider, key, default)

    def _scoring_model(
        self, provider: str, key: KeyChoice, model: str, from_flag: bool
    ) -> ModelChoice:
        self._say(f"Scoring model: {model} on {PROVIDER_LABELS[provider]}.")
        return self._check_model(
            provider, key, model, interactive=not (from_flag or self.options.yes)
        )

    def _catalogue(self, key: KeyChoice) -> list[str]:
        if self._catalogue_ids is None:
            try:
                models = self.clients.list_openrouter_models(key.value)
                self._catalogue_ids = [m.id for m in models]
            except Exception:  # a convenience only: typing a name works without it
                self._say("Could not load OpenRouter's model list; type the model name instead.")
                self._catalogue_ids = []
        return self._catalogue_ids

    def _pick_model(self, slot: str, provider: str, key: KeyChoice, default: str) -> ModelChoice:
        """Ask for a model name until one answers the tiny request."""
        ids = self._catalogue(key) if provider == OPENROUTER else []
        if ids:
            self._say(
                f"OpenRouter offers {len(ids)} models. Type part of a name to filter "
                "(Tab completes), or press Enter for the default."
            )
        while True:
            answer = self.asker.ask(f"{slot} model [{default}]: ", completions=ids or None).strip()
            model = answer or default
            if ids and model not in ids:
                matches = filter_models(ids, model)
                if len(matches) == 1:
                    model = matches[0]
                    self._say(f"Using {model}.")
                elif matches:
                    self._say(f"{len(matches)} models match '{model}':")
                    for match in matches[:MATCHES_SHOWN]:
                        self._say(f"  {match}")
                    if len(matches) > MATCHES_SHOWN:
                        self._say(f"  ... and {len(matches) - MATCHES_SHOWN} more.")
                    self._say("Type the full name, or more of it.")
                    continue
                else:
                    self._say(f"No OpenRouter model matches '{model}'.")
                    continue
            try:
                return self._check_model(provider, key, model, interactive=True)
            except _AskAgain:
                continue

    def _check_model(
        self, provider: str, key: KeyChoice, model: str, *, interactive: bool
    ) -> ModelChoice:
        choice = ModelChoice(provider, model, key)
        if not self.options.check:
            return choice
        while True:
            self._say(f"Checking {model} with one tiny request...")
            result = probe(self.clients, provider, model, key.value)
            if result.ok:
                self._say(f"{model} answered in {result.seconds:.1f} s.")
                return choice
            if result.temporary:
                action = self._temporary(result, model, interactive, "another model")
                if action == "retry":
                    continue
                if action == "keep":
                    return choice
                raise _AskAgain()
            if self._handle_failure(result, interactive, what="model"):
                return choice
            raise _AskAgain()

    # Writing the files ----------------------------------------------------------------------

    def _write(
        self, primary: ModelChoice, secondary: ModelChoice | None, scorer: ScorerChoice
    ) -> SetupResult:
        updates: dict[str, object] = {
            "writers.primary.provider": primary.provider,
            "writers.primary.model": primary.model,
            "writers.primary.key_env": primary.key.key_env,
        }
        for part in ("provider", "model", "key_env"):
            updates[f"writers.secondary.{part}"] = None
        if secondary is not None:
            updates["writers.secondary.provider"] = secondary.provider
            updates["writers.secondary.model"] = secondary.model
            updates["writers.secondary.key_env"] = secondary.key.key_env
        s = scorer.model
        if scorer.kind == "default":
            scorer_values = {"provider": None, "model": None, "key_env": None}
        elif scorer.kind == "model":
            scorer_values = {"provider": None, "model": s.model, "key_env": None}
        else:
            scorer_values = {"provider": s.provider, "model": s.model, "key_env": s.key.key_env}
        updates.update({f"scorer.{k}": v for k, v in scorer_values.items()})

        existing = (
            self.config_file.read_text(encoding="utf-8") if self.config_file.is_file() else ""
        )
        text = apply_updates(existing or NEW_FILE_HEADER, updates, source=str(self.config_file))
        try:
            check_loads(self.config_file, text, self.environ)
        except SettingsError as problem:
            raise SetupError(f"{problem} Nothing was written.") from None

        stored: Path | None = None
        to_store: dict[str, str] = {}
        for choice in (primary, secondary, s):
            if choice is not None and choice.key.store:
                to_store[choice.key.key_env] = choice.key.value
        for key_env, value in to_store.items():
            stored = store_key(key_env, value, self.credentials_file)
        save_settings_file(self.config_file, text, self.environ)

        self._say(f"Wrote {self.config_file}")
        if stored is not None:
            names = ", ".join(sorted(to_store))
            self._say(f"Stored {names} in {stored} (readable by you only).")
        self._note_overrides(primary)
        self._say("Run 'shannon doctor' any time to check the models again.")
        return SetupResult(self.config_file, stored, primary, secondary, scorer, tuple(self.notes))

    def _note_overrides(self, primary: ModelChoice) -> None:
        """Say so when a project file or an environment variable overrides what was written."""
        try:
            settings = load_settings(environ=self.environ)
        except SettingsError as problem:
            note = f"Note: the settings as a whole do not load yet: {problem}"
            self._say(note)
            self.notes.append(note)
            return
        user = str(self.config_file)
        for name in ("writers.primary.provider", "writers.primary.model", "scorer.model"):
            source = settings.source_of(name)
            if source.startswith("environment variable") or (
                source.endswith("config.toml") and source != user
            ):
                note = f"Note: {name} is overridden by {source}."
                self._say(note)
                self.notes.append(note)


class _AskAgain(Exception):
    """The model check failed and the person should be asked for another model."""
