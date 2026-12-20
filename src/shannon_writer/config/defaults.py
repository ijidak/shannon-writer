"""Built-in defaults: providers, their default models, and every tuning value.

This is the one module that names models. Nothing else in the program may hard-wire a provider,
a model or a tuning value: each is a default here that a settings file or an environment
variable can change.

Model names were checked on 2026-12-06 against each provider's own documentation and its model
list endpoint (Anthropic: the Claude models overview; Google: the Gemini API models page;
Cerebras: the inference docs model overview; OpenRouter: its public model list). Model names
change often. Re-check this table when a provider retires a model.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ProviderDefaults:
    """What the program uses for one provider when the settings say nothing more."""

    key_env: str  # environment variable that holds the provider's API key
    writing_model: str  # a capable model for planning, drafting, stitching and humanizing
    scoring_model: str  # a small, fast, cheap model for the edit loop's many small requests


# The order here is the order shown in messages. The first is the built-in default provider.
PROVIDER_DEFAULTS: dict[str, ProviderDefaults] = {
    # OpenRouter names other providers' models as "<maker>/<model>". Its Claude entries use a
    # dot ("claude-sonnet-5.5"), unlike Anthropic's own dash ("claude-sonnet-5-5").
    "openrouter": ProviderDefaults(
        key_env="OPENROUTER_API_KEY",
        writing_model="anthropic/claude-sonnet-5.5",
        scoring_model="anthropic/claude-haiku-5.5",
    ),
    "anthropic": ProviderDefaults(
        key_env="ANTHROPIC_API_KEY",
        writing_model="claude-sonnet-5-5",
        scoring_model="claude-haiku-5-5",
    ),
    # The 3.x Flash and Flash-Lite models listed as stable. The Gemini 4 models are unlabelled.
    "google": ProviderDefaults(
        key_env="GEMINI_API_KEY",
        writing_model="gemini-3.8-flash",
        scoring_model="gemini-3.5-flash-lite",
    ),
    # Cerebras serves two models at the time of writing, so both roles use the faster one.
    "cerebras": ProviderDefaults(
        key_env="CEREBRAS_API_KEY",
        writing_model="gpt-oss-120b",
        scoring_model="gpt-oss-120b",
    ),
}

PROVIDERS: tuple[str, ...] = tuple(PROVIDER_DEFAULTS)
DEFAULT_PROVIDER = "openrouter"

# On OpenRouter both writers can use the same key, so `shannon setup` offers as the second writer
# the first of these whose maker (the part before "/") differs from the primary writer's. A
# second writer from another maker is what makes one model's review of the other worth having.
# Checked against OpenRouter's model list on 2026-12-07.
OPENROUTER_SECOND_WRITER_MODELS: tuple[str, ...] = (
    "anthropic/claude-sonnet-5.5",
    "google/gemini-3.8-flash",
)

# The edit loop makes hundreds of small scoring requests per piece, so several run at once.
DEFAULT_SCORER_MAX_CONCURRENCY = 8

# The jobs a writing model can do, and which of the two configured writers does each. The first
# five are the outlined type's. The last two are the persuasive type's: the Writer that writes the
# article, and the Reader, a simulated person who questions it. The Reader should be a different
# model from the Writer (RL-4 of the persuasive specification).
ROLE_NAMES: tuple[str, ...] = (
    "planner",
    "drafter",
    "stitcher",
    "humanizer",
    "reviewer",
    "persuasive_writer",
    "reader",
)
PERSUASIVE_ROLE_NAMES: tuple[str, ...] = ("persuasive_writer", "reader")
WRITER_NAMES: tuple[str, ...] = ("primary", "secondary")
DEFAULT_ROLES: dict[str, str] = {
    "planner": "primary",
    "drafter": "primary",
    "stitcher": "primary",
    "humanizer": "primary",
    "reviewer": "secondary",
    "persuasive_writer": "primary",
    "reader": "secondary",
}

# The limits of the persuasive flow: Table 3 of the persuasive specification. The names are the
# settings'; the symbols are the specification's. Retries of a failed request are the existing
# ``parameters.t_max`` (T_max).
DEFAULT_PERSUASIVE: dict[str, Any] = {
    "max_starts": 3,  # N_s: most attempts at an agreement, each from a different starting truth
    "max_rounds": 3,  # N_r: most rounds in each negotiation of an attempt
    "answers_per_question": 1,  # g: most segments that may answer one question
    "pause_every": 20,  # X_max: accepted questions between pauses
    "max_revisions": 2,  # N_v: most revision passes after the Reader says no to the draft
    "length": 8,  # n*: requested length, in body segments
    "accept_rate": 0.4,  # alpha-hat: share of questions expected to be accepted (sizes the outline)
    "min_truths": 3,  # n_min: smallest starting outline, and the fewest truths a project may have
}

# Where a second writer can review the first one's work. The edit loop is not listed: it moves
# and removes sentences and never rewrites them, so there is no new prose to review.
# At "outline" and "draft" the first writer revises after the reviewer's critique. At "final"
# the reviewer's notes only go into the report, so reviewing there is opt-in and is not a
# default.
REVIEW_STAGES: tuple[str, ...] = ("outline", "draft", "final")
DEFAULT_REVIEW_ENABLED = False
DEFAULT_REVIEW_STAGES: tuple[str, ...] = ("outline", "draft")
DEFAULT_REVIEW_ROUNDS = 1

# The tuning values of the specification's Table 2 (Parameters). The values are the table's
# illustrative ones, plus the reorder margin eps_r, which the table does not have (ADR 0019).
# Names follow the table: eps is epsilon, rho is rho, and so on.
DEFAULT_PARAMETERS: dict[str, Any] = {
    "eps_plan": 0.10,  # largest gap between a section's share of planned utility and of length
    "rho_open": 0.20,  # largest share of planned utility in the opening
    "theta_lo": 0.5,  # merge threshold, as a multiple of the median paragraph signal
    "theta_hi": 2.0,  # split threshold, as a multiple of the median paragraph signal
    "delta_lo": 0.1,  # lower edge of the preferred disjointedness band for a body paragraph
    "delta_hi": 0.7,  # upper edge of that band
    "windows": (3, 9),  # lengths of the n-sentence windows reported (the table's W)
    "eps_d": 0.02,  # stability tolerance for mean disjointedness
    "eps_gamma": 0.05,  # stability tolerance for signal smoothness
    "nu_max": 0,  # noise sentences tolerated in a stable measurement
    "k_max": 5,  # largest number of reshuffles
    "r_max": 2,  # largest number of re-plans or redrafts
    "t_max": 2,  # largest number of retries of a failed request
    "r_exact": 8,  # largest section for which the best order is required
    # Not in Table 2 (ADR 0019): a section is reordered only if its cost falls by more than this.
    # Disjointedness comes in steps of 0.1 and one link can vary by 0.1 to 0.3 between scorings,
    # so 0.3 is three steps of the scale. 0 gives the specification's rule exactly.
    "eps_r": 0.3,
    "eps_f": 0.05,  # tolerance of the final check
}
