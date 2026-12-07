"""The ``shannon setup`` and ``shannon doctor`` command lines."""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Mapping

from shannon_writer.config import defaults as d
from shannon_writer.config.errors import SettingsError
from shannon_writer.setup.asker import Asker, ConsoleAsker, SetupCancelled
from shannon_writer.setup.doctor import run_doctor
from shannon_writer.setup.probe import Clients
from shannon_writer.setup.wizard import SetupError, SetupOptions, SetupWizard

SETUP_EPILOG = """\
With no options, setup asks its questions one at a time. Any option answers its question up
front; --yes takes the default for every question left, so setup can run from a script.
Keys are never given on the command line: name the environment variable that holds each one.

examples:
  shannon setup
  shannon setup --yes                                  # OpenRouter, key in OPENROUTER_API_KEY
  shannon setup --provider anthropic --yes             # Anthropic directly, ANTHROPIC_API_KEY
  shannon setup --provider openrouter --model anthropic/claude-sonnet-5.5 \\
      --secondary-model google/gemini-3.8-flash --yes
  shannon setup --provider anthropic --scorer-provider cerebras --yes
  shannon setup --key-env MY_OPENROUTER_KEY --store-keys --yes
"""

DOCTOR_EPILOG = """\
Each check sends one tiny request (a few tokens) to each configured model. The exit code is 0
when every model answered and 1 otherwise. Keys are never printed.

examples:
  shannon doctor
  shannon doctor --offline      # only check that each key is found
"""


def configure_setup_parser(parser: argparse.ArgumentParser) -> None:
    parser.formatter_class = argparse.RawDescriptionHelpFormatter
    parser.epilog = SETUP_EPILOG
    providers = list(d.PROVIDERS)
    parser.add_argument(
        "--route",
        choices=["openrouter", "own"],
        help="openrouter (one key for every model; recommended) or own (your provider keys)",
    )
    parser.add_argument("--provider", choices=providers, help="provider of the primary writer")
    parser.add_argument(
        "--key-env", metavar="NAME", help="environment variable that holds the primary key"
    )
    parser.add_argument("--model", metavar="NAME", help="primary writing model")
    second = parser.add_mutually_exclusive_group()
    second.add_argument(
        "--secondary", action="store_true", default=None, help="add a second writing model"
    )
    second.add_argument(
        "--no-secondary", dest="secondary", action="store_false", help="no second writing model"
    )
    parser.add_argument(
        "--secondary-provider", choices=providers, help="provider of the second writer"
    )
    parser.add_argument("--secondary-model", metavar="NAME", help="second writing model")
    parser.add_argument(
        "--secondary-key-env", metavar="NAME", help="environment variable with the second key"
    )
    parser.add_argument(
        "--scorer-same-as-primary",
        action="store_true",
        help="score with the primary writing model itself",
    )
    parser.add_argument("--scorer-provider", choices=providers, help="provider of the scorer")
    parser.add_argument(
        "--scorer-model",
        metavar="NAME",
        help="scoring model (default: the scorer provider's default scoring model)",
    )
    parser.add_argument(
        "--scorer-key-env", metavar="NAME", help="environment variable with the scorer's key"
    )
    parser.add_argument(
        "--store-keys",
        action="store_true",
        help="copy the keys found in environment variables into credentials.toml",
    )
    parser.add_argument(
        "--no-check", dest="check", action="store_false", help="skip the tiny test requests"
    )
    parser.add_argument(
        "-y", "--yes", action="store_true", help="take the default for every question left"
    )


def configure_doctor_parser(parser: argparse.ArgumentParser) -> None:
    parser.formatter_class = argparse.RawDescriptionHelpFormatter
    parser.epilog = DOCTOR_EPILOG
    parser.add_argument(
        "--offline", action="store_true", help="only look for the keys; send no requests"
    )


def options_from(args: argparse.Namespace) -> SetupOptions:
    if args.scorer_same_as_primary and (args.scorer_provider or args.scorer_model):
        raise SetupError(
            "--scorer-same-as-primary cannot be combined with --scorer-provider or --scorer-model."
        )
    if args.secondary is False and (args.secondary_provider or args.secondary_model):
        raise SetupError(
            "--no-secondary cannot be combined with --secondary-provider or --secondary-model."
        )
    if args.route == "openrouter" and args.provider not in (None, "openrouter"):
        raise SetupError(f"--route openrouter cannot be combined with --provider {args.provider}.")
    if args.route == "own" and args.provider == "openrouter":
        raise SetupError("--route own needs --provider anthropic, google or cerebras.")
    return SetupOptions(
        route=args.route,
        provider=args.provider,
        key_env=args.key_env,
        model=args.model,
        secondary=args.secondary,
        secondary_provider=args.secondary_provider,
        secondary_model=args.secondary_model,
        secondary_key_env=args.secondary_key_env,
        scorer_same_as_primary=args.scorer_same_as_primary,
        scorer_provider=args.scorer_provider,
        scorer_model=args.scorer_model,
        scorer_key_env=args.scorer_key_env,
        store_keys=args.store_keys,
        check=args.check,
        yes=args.yes,
    )


def run_setup_wizard(
    options: SetupOptions,
    *,
    asker: Asker | None = None,
    clients: Clients | None = None,
    environ: Mapping[str, str] | None = None,
) -> int:
    """Run the wizard and turn its outcome into an exit code and a message."""
    asker = asker or ConsoleAsker()
    try:
        SetupWizard(asker, options, clients=clients or Clients(), environ=environ).run()
    except SetupCancelled:
        asker.say("")
        asker.say("Setup cancelled. Nothing was written.")
        return 1
    except (SetupError, SettingsError) as problem:
        print(f"shannon setup: {problem}", file=sys.stderr)
        return 1
    return 0


def run_setup(args: argparse.Namespace, environ: Mapping[str, str] | None = None) -> int:
    try:
        options = options_from(args)
    except SetupError as problem:
        print(f"shannon setup: {problem}", file=sys.stderr)
        return 2
    return run_setup_wizard(options, environ=environ, clients=Clients())


def run_doctor_command(args: argparse.Namespace, environ: Mapping[str, str] | None = None) -> int:
    return run_doctor(
        clients=Clients(),
        environ=os.environ if environ is None else environ,
        offline=args.offline,
        err=lambda text: print(text, file=sys.stderr),
    )
