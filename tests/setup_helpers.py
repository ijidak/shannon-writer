"""Fake providers for the setup and doctor tests: no test reaches a model or the network."""

from __future__ import annotations

import itertools

from shannon_writer.models import FakeWriter, OpenRouterModel
from shannon_writer.setup.probe import Clients

CATALOGUE = [
    "anthropic/claude-haiku-5.5",
    "anthropic/claude-sonnet-5.5",
    "google/gemini-3.5-flash-lite",
    "google/gemini-3.8-flash",
    "openai/gpt-oss-120b",
    "openai/gpt-oss-20b",
]


class FakeProviders:
    """Builds FakeWriters that answer "OK", or raise the failure scripted for them.

    ``failures`` maps a key value, a (provider, model) pair or a provider name to an exception
    instance (raised once) or a list of them (raised in turn, then "OK").
    """

    def __init__(self, failures=None, catalogue=None, catalogue_error=None):
        self.failures = {
            k: (v if isinstance(v, list) else [v]) for k, v in (failures or {}).items()
        }
        self.catalogue = CATALOGUE if catalogue is None else catalogue
        self.catalogue_error = catalogue_error
        self.calls: list[tuple[str, str, str]] = []
        self.catalogue_calls = 0
        self._ticks = itertools.count()
        self.sleeps: list[float] = []  # the waits between retries, not actually waited

    def build_writer(self, provider, model, key):
        self.calls.append((provider, model, key))
        for lookup in (key, (provider, model), provider):
            queue = self.failures.get(lookup)
            if queue:
                return FakeWriter([queue.pop(0)], provider=provider, model=model)
        return FakeWriter(["OK"], provider=provider, model=model)

    def list_models(self, key):
        self.catalogue_calls += 1
        if self.catalogue_error is not None:
            raise self.catalogue_error
        return [OpenRouterModel(id=i, name=i) for i in self.catalogue]

    def clock(self):
        # Each request appears to take 0.25 s.
        return next(self._ticks) * 0.25

    def clients(self) -> Clients:
        return Clients(
            build_writer=self.build_writer,
            list_openrouter_models=self.list_models,
            clock=self.clock,
            sleep=self.sleeps.append,
        )

    def models_called(self):
        return [(provider, model) for provider, model, _ in self.calls]
