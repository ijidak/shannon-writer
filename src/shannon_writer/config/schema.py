"""The list of every setting: its name, type, default, environment variable and meaning.

This table drives everything else: reading and checking a settings file, the environment
overrides, ``shannon config get/set/show``, and the Settings section of the README.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any

from shannon_writer.config import defaults as d

# Kinds of value.
PROVIDER = "provider"
TEXT = "text"
ENV_NAME = "env_name"
BOOL = "bool"
INT = "int"
FLOAT = "float"
INT_LIST = "int_list"
STAGE_LIST = "stage_list"
ROLE = "role"

# The names of the tables a settings file may contain.
TABLES = frozenset(
    {
        "writers",
        "writers.primary",
        "writers.secondary",
        "scorer",
        "roles",
        "review",
        "parameters",
        "persuasive",
    }
)

_ENV_PREFIXES = (
    ("writers.primary.", "SHANNON_WRITER_PRIMARY_"),
    ("writers.secondary.", "SHANNON_WRITER_SECONDARY_"),
    ("scorer.", "SHANNON_SCORER_"),
    ("roles.", "SHANNON_ROLE_"),
    ("review.", "SHANNON_REVIEW_"),
    ("parameters.", "SHANNON_PARAM_"),
    ("persuasive.", "SHANNON_PERSUASIVE_"),
)

# A key_env must look like the name of an environment variable in capitals. The pattern is
# deliberately strict, and an error about it never repeats the value: a person who pastes the
# key itself in place of the variable's name must not see it printed.
ENV_NAME_PATTERN = re.compile(r"[A-Z][A-Z0-9_]{1,63}")

_TRUE = {"true", "yes", "on", "1"}
_FALSE = {"false", "no", "off", "0"}


@dataclass(frozen=True)
class SettingSpec:
    name: str
    kind: str
    description: str
    default_text: str  # what the README and ``--help`` say the default is
    minimum: float | None = None
    maximum: float | None = None
    below: float | None = None  # the value must be less than this (an open upper limit)

    @property
    def env_var(self) -> str:
        for prefix, env_prefix in _ENV_PREFIXES:
            if self.name.startswith(prefix):
                return env_prefix + self.name[len(prefix) :].upper()
        raise AssertionError(f"no environment prefix for {self.name}")  # pragma: no cover

    @property
    def section(self) -> str:
        return self.name.rsplit(".", 1)[0]


def _writer_specs(which: str) -> list[SettingSpec]:
    optional = which == "secondary"
    who = (
        "second writing model, which can review the first one's work"
        if optional
        else ("main writing model")
    )
    return [
        SettingSpec(
            f"writers.{which}.provider",
            PROVIDER,
            f"Provider of the {who}: {', '.join(d.PROVIDERS)}.",
            "not set (no second writer)" if optional else d.DEFAULT_PROVIDER,
        ),
        SettingSpec(
            f"writers.{which}.model",
            TEXT,
            f"Model name for the {which} writer.",
            "the provider's default writing model",
        ),
        SettingSpec(
            f"writers.{which}.key_env",
            ENV_NAME,
            f"Name of the environment variable that holds the {which} writer's API key.",
            "the provider's usual variable",
        ),
    ]


_ROLE_MEANING = {
    "persuasive_writer": (
        "Which writer plays the Writer of the persuasive type, which writes the article: "
        "primary or secondary."
    ),
    "reader": (
        "Which writer plays the Reader of the persuasive type, a simulated person who questions "
        "the article: primary or secondary. It should not be the model that plays the Writer. "
        "With no second writer configured, the primary writer plays both, and a note says so."
    ),
}

_CORE_SPECS: tuple[SettingSpec, ...] = (
    *_writer_specs("primary"),
    *_writer_specs("secondary"),
    SettingSpec(
        "scorer.provider",
        PROVIDER,
        "Provider of the model that scores sentences and paragraphs in the edit loop. "
        "May differ from both writers'.",
        "the primary writer's provider",
    ),
    SettingSpec(
        "scorer.model",
        TEXT,
        "Scoring model. Pick a small, fast, inexpensive one: the edit loop makes hundreds of "
        "small requests per piece.",
        "the default scoring model of the scorer's provider",
    ),
    SettingSpec(
        "scorer.key_env",
        ENV_NAME,
        "Name of the environment variable that holds the scorer's API key.",
        "the primary writer's key variable (the scorer provider's usual one if "
        "scorer.provider is set)",
    ),
    SettingSpec(
        "scorer.max_concurrency",
        INT,
        "Most scoring requests in flight at once.",
        str(d.DEFAULT_SCORER_MAX_CONCURRENCY),
        minimum=1,
    ),
    *(
        SettingSpec(
            f"roles.{role}",
            ROLE,
            _ROLE_MEANING.get(role, f"Which writer acts as the {role}: primary or secondary."),
            d.DEFAULT_ROLES[role],
        )
        for role in d.ROLE_NAMES
    ),
    SettingSpec(
        "review.enabled",
        BOOL,
        "Whether the reviewer checks the other writer's work. Needs writers.secondary.",
        "false",
    ),
    SettingSpec(
        "review.stages",
        STAGE_LIST,
        f"Where review happens: any of {', '.join(d.REVIEW_STAGES)}. At outline and draft the "
        "first writer revises after the critique; at final the notes only go into the report.",
        ", ".join(d.DEFAULT_REVIEW_STAGES),
    ),
    SettingSpec(
        "review.rounds",
        INT,
        "Most review rounds per stage.",
        str(d.DEFAULT_REVIEW_ROUNDS),
        minimum=1,
    ),
    SettingSpec(
        "parameters.eps_plan",
        FLOAT,
        "Largest allowed gap between a section's share of planned utility and its share of "
        "length (epsilon_plan).",
        "0.10",
        0,
        1,
    ),
    SettingSpec(
        "parameters.rho_open",
        FLOAT,
        "Largest share of planned utility in the opening (rho_open).",
        "0.20",
        0,
        1,
    ),
    SettingSpec(
        "parameters.theta_lo",
        FLOAT,
        "Merge threshold, as a multiple of the median paragraph signal (theta_lo).",
        "0.5",
        0,
    ),
    SettingSpec(
        "parameters.theta_hi",
        FLOAT,
        "Split threshold, as a multiple of the median paragraph signal (theta_hi).",
        "2",
        0,
    ),
    SettingSpec(
        "parameters.delta_lo",
        FLOAT,
        "Lower edge of the preferred disjointedness band for a body paragraph (delta_lo).",
        "0.1",
        0,
        1,
    ),
    SettingSpec(
        "parameters.delta_hi",
        FLOAT,
        "Upper edge of that band (delta_hi).",
        "0.7",
        0,
        1,
    ),
    SettingSpec(
        "parameters.windows",
        INT_LIST,
        "Lengths of the n-sentence windows reported (W).",
        "3, 9",
    ),
    SettingSpec(
        "parameters.eps_d",
        FLOAT,
        "Stability tolerance for mean disjointedness (epsilon_D).",
        "0.02",
        0,
    ),
    SettingSpec(
        "parameters.eps_gamma",
        FLOAT,
        "Stability tolerance for signal smoothness (epsilon_Gamma).",
        "0.05",
        0,
    ),
    SettingSpec(
        "parameters.nu_max",
        INT,
        "Noise sentences tolerated in a stable measurement (nu_max).",
        "0",
        minimum=0,
    ),
    SettingSpec(
        "parameters.k_max",
        INT,
        "Largest number of reshuffles (K_max).",
        "5",
        minimum=0,
    ),
    SettingSpec(
        "parameters.r_max",
        INT,
        "Largest number of re-plans or redrafts (R_max).",
        "2",
        minimum=0,
    ),
    SettingSpec(
        "parameters.t_max",
        INT,
        "Largest number of retries of a failed request (T_max).",
        "2",
        minimum=0,
    ),
    SettingSpec(
        "parameters.r_exact",
        INT,
        "Largest section for which the best order is required (r_exact).",
        "8",
        minimum=1,
    ),
    SettingSpec(
        "parameters.eps_r",
        FLOAT,
        "Reorder margin: a section is reordered only if its total disjointedness falls by more "
        "than this (epsilon_R; not in the specification's Table 2, see ADR 0019). 0 reorders on "
        "any fall, as the specification says.",
        "0.3",
        0,
    ),
    SettingSpec(
        "parameters.eps_f",
        FLOAT,
        "Tolerance of the final check (epsilon_F).",
        "0.05",
        0,
    ),
)

_PERSUASIVE_SPECS: tuple[SettingSpec, ...] = (
    SettingSpec(
        "persuasive.max_starts",
        INT,
        "Most attempts at an agreement on a thesis, each from a different starting truth (N_s).",
        str(d.DEFAULT_PERSUASIVE["max_starts"]),
        minimum=1,
    ),
    SettingSpec(
        "persuasive.max_rounds",
        INT,
        "Most rounds in each negotiation of an attempt (N_r).",
        str(d.DEFAULT_PERSUASIVE["max_rounds"]),
        minimum=1,
    ),
    SettingSpec(
        "persuasive.answers_per_question",
        INT,
        "Most segments that may answer one question of the Reader (g).",
        str(d.DEFAULT_PERSUASIVE["answers_per_question"]),
        minimum=1,
    ),
    SettingSpec(
        "persuasive.pause_every",
        INT,
        "Number of accepted questions between pauses (X_max).",
        str(d.DEFAULT_PERSUASIVE["pause_every"]),
        minimum=1,
    ),
    SettingSpec(
        "persuasive.max_revisions",
        INT,
        "Most revision passes after the Reader says no to the draft (N_v).",
        str(d.DEFAULT_PERSUASIVE["max_revisions"]),
        minimum=1,
    ),
    SettingSpec(
        "persuasive.length",
        INT,
        "Requested length of the article, in body segments (n*). A segment is one paragraph "
        "with its heading, if it has one.",
        str(d.DEFAULT_PERSUASIVE["length"]),
        minimum=1,
    ),
    SettingSpec(
        "persuasive.accept_rate",
        FLOAT,
        "Share of the Reader's questions expected to be accepted, from 0 up to but not "
        "including 1. Used only to size the starting outline (alpha-hat).",
        "0.4",
        minimum=0,
        below=1,
    ),
    SettingSpec(
        "persuasive.min_truths",
        INT,
        "Smallest starting outline, and the fewest truths a project may have (n_min).",
        str(d.DEFAULT_PERSUASIVE["min_truths"]),
        minimum=1,
    ),
)

SPECS: tuple[SettingSpec, ...] = (*_CORE_SPECS, *_PERSUASIVE_SPECS)

SPEC_BY_NAME: dict[str, SettingSpec] = {spec.name: spec for spec in SPECS}
SPEC_BY_ENV: dict[str, SettingSpec] = {spec.env_var: spec for spec in SPECS}


def _check_range(spec: SettingSpec, number: float) -> None:
    if spec.minimum is not None and number < spec.minimum:
        raise ValueError(_number_requirement(spec))
    if spec.maximum is not None and number > spec.maximum:
        raise ValueError(_number_requirement(spec))
    if spec.below is not None and number >= spec.below:
        raise ValueError(_number_requirement(spec))


def _number_requirement(spec: SettingSpec) -> str:
    noun = "a whole number" if spec.kind == INT else "a number"
    if spec.minimum is not None and spec.below is not None:
        return f"must be {noun} from {spec.minimum:g} up to but not including {spec.below:g}"
    if spec.minimum is not None and spec.maximum is not None:
        return f"must be {noun} from {spec.minimum:g} to {spec.maximum:g}"
    if spec.minimum is not None:
        return f"must be {noun} of {spec.minimum:g} or more"
    return f"must be {noun}"


def _shown(raw: Any) -> str:
    return repr(raw)


def coerce(spec: SettingSpec, raw: Any, *, from_text: bool) -> Any:
    """Check ``raw`` against the setting's type and return the clean value.

    ``from_text`` is True for an environment variable or a command-line value, which always
    arrive as text (lists are comma-separated). A TOML file's values already have types, and
    are held to them. Raises ValueError with a plain reason that starts with "must be".
    """
    kind = spec.kind
    if kind == PROVIDER:
        if isinstance(raw, str) and raw.strip().lower() in d.PROVIDERS:
            return raw.strip().lower()
        raise ValueError(f"must be one of {', '.join(d.PROVIDERS)} (got {_shown(raw)})")
    if kind == TEXT:
        if isinstance(raw, str) and raw.strip():
            return raw.strip()
        raise ValueError("must be a non-empty piece of text, such as a model name")
    if kind == ENV_NAME:
        # Never repeat the value in this message: it may be a key pasted by mistake.
        if isinstance(raw, str) and ENV_NAME_PATTERN.fullmatch(raw.strip()):
            return raw.strip()
        raise ValueError(
            "must be the NAME of an environment variable, in capitals, such as "
            "OPENROUTER_API_KEY. It must not be the key itself"
        )
    if kind == ROLE:
        if isinstance(raw, str) and raw.strip().lower() in d.WRITER_NAMES:
            return raw.strip().lower()
        raise ValueError(f"must be 'primary' or 'secondary' (got {_shown(raw)})")
    if kind == BOOL:
        if isinstance(raw, bool):
            return raw
        if from_text and isinstance(raw, str):
            word = raw.strip().lower()
            if word in _TRUE:
                return True
            if word in _FALSE:
                return False
        raise ValueError(f"must be true or false (got {_shown(raw)})")
    if kind == INT:
        number: int | None = None
        if isinstance(raw, int) and not isinstance(raw, bool):
            number = raw
        elif from_text and isinstance(raw, str) and re.fullmatch(r"[+-]?\d+", raw.strip()):
            number = int(raw.strip())
        if number is None:
            raise ValueError(f"{_number_requirement(spec)} (got {_shown(raw)})")
        try:
            _check_range(spec, number)
        except ValueError as problem:
            raise ValueError(f"{problem} (got {number})") from None
        return number
    if kind == FLOAT:
        value: float | None = None
        if isinstance(raw, (int, float)) and not isinstance(raw, bool):
            value = float(raw)
        elif from_text and isinstance(raw, str):
            try:
                value = float(raw.strip())
            except ValueError:
                value = None
        if value is None or not math.isfinite(value):
            raise ValueError(f"{_number_requirement(spec)} (got {_shown(raw)})")
        try:
            _check_range(spec, value)
        except ValueError as problem:
            raise ValueError(f"{problem} (got {value:g})") from None
        return value
    items = _as_list(raw, from_text)
    if kind == INT_LIST:
        numbers: list[int] = []
        for item in items or ():
            if from_text and isinstance(item, str) and re.fullmatch(r"\d+", item):
                item = int(item)
            if isinstance(item, bool) or not isinstance(item, int) or item < 1:
                items = None
                break
            numbers.append(item)
        if items is None or not numbers:
            raise ValueError(
                f"must be a list of whole numbers of 1 or more, such as [3, 9] (got {_shown(raw)})"
            )
        return tuple(numbers)
    if kind == STAGE_LIST:
        stages = [s.strip().lower() if isinstance(s, str) else s for s in items or ()]
        if items is None or any(s not in d.REVIEW_STAGES for s in stages):
            raise ValueError(
                f"must be a list drawn from {', '.join(d.REVIEW_STAGES)} (got {_shown(raw)})"
            )
        return tuple(dict.fromkeys(stages))  # drop repeats, keep the order
    raise AssertionError(f"unknown kind {kind}")  # pragma: no cover


def _as_list(raw: Any, from_text: bool) -> list[Any] | None:
    if isinstance(raw, list):
        return raw
    if from_text and isinstance(raw, str):
        return [part.strip() for part in raw.split(",") if part.strip()]
    return None


def format_value(value: Any) -> str:
    """A value as ``config get`` and ``config show`` print it."""
    if value is None:
        return "(not set)"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (tuple, list)):
        return ", ".join(str(v) for v in value)
    if isinstance(value, float):
        return f"{value:g}"
    return str(value)
