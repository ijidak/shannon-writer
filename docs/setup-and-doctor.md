# `shannon setup` and `shannon doctor` in full

You need an API key of your own. The simplest is one [OpenRouter](https://openrouter.ai) key,
which reaches Claude models, Gemini models and open models hosted by Cerebras. You can use
Anthropic, Google (Gemini) or Cerebras keys directly instead.

```bash
shannon setup      # the guided questions (typing `shannon` with nothing set up runs this first)
shannon doctor     # check every configured model with one tiny request
```

`shannon setup` asks, one at a time:

1. **The route**: "Use OpenRouter (recommended)" or "Use my own provider keys" (then which of
   Anthropic, Google or Cerebras).
2. **The key.** A key already in the usual environment variable (such as `OPENROUTER_API_KEY`) or
   in `credentials.toml` is offered first. Otherwise paste the key (it is not shown as you type),
   or type the name of an environment variable that holds it. One tiny request checks it.
3. **The primary writing model.** On OpenRouter, the list comes from OpenRouter: type part of a
   name to filter it (Tab completes), or press Enter for the default.
4. **"Add a second writing model from a different provider, so one can review the other?
   (optional)"** If yes, the second writer is set up the same way.
5. **The scoring model.** "Scoring makes hundreds of small requests per piece, so a small, fast
   model works best." Accept the provider's default scoring model, name another model, choose a
   different provider (and give its key), or choose "Same as the primary writer".

Each chosen model gets one tiny test request. A refused key, an empty account or an unknown model
stops you there; a provider that is busy, rate limiting or unreachable only earns a warning (after
two more tries), and the choice is kept so you can run `shannon doctor` later. Setup then writes `config.toml` (only the model
settings; other settings and comments in an existing file are kept) and stores any key you typed
in `credentials.toml`, readable by you only. A key you named by environment variable stays there
and is not copied. If the usual variable is already set but you typed a different key, the typed
key is stored as `SHANNON_<PROVIDER>_API_KEY`, because an environment variable would otherwise win
over it. Ctrl-C at any question stops setup and writes nothing.

Every question has a flag, and `--yes` takes the default for the rest, so setup can be scripted.
Keys never go on the command line: name the variable that holds each one.

```bash
shannon setup --yes                                   # OpenRouter, key in OPENROUTER_API_KEY
shannon setup --provider anthropic --yes              # Anthropic directly, key in ANTHROPIC_API_KEY
shannon setup --provider openrouter --model anthropic/claude-sonnet-5.5 \
    --secondary-model google/gemini-3.8-flash --yes   # two writers through one OpenRouter key
shannon setup --provider anthropic --scorer-provider cerebras --yes
shannon setup --key-env MY_ROUTER_KEY --store-keys --yes   # copy that key into credentials.toml
shannon setup --help                                  # every flag
```

| Flag | Answers |
|---|---|
| `--route openrouter\|own`, `--provider P` | the route and the primary writer's provider |
| `--key-env NAME`, `--model NAME` | the primary writer's key variable and model |
| `--secondary` / `--no-secondary` | whether to add a second writer |
| `--secondary-provider P`, `--secondary-model NAME`, `--secondary-key-env NAME` | the second writer |
| `--scorer-provider P`, `--scorer-model NAME`, `--scorer-key-env NAME` | the scoring model |
| `--scorer-same-as-primary` | score with the primary writing model itself |
| `--store-keys` | copy keys found in environment variables into `credentials.toml` |
| `--no-check` | skip the tiny test requests |
| `-y`, `--yes` | take the default for every question not answered by a flag |

`shannon doctor` prints one line per configured model and exits with code 1 if any failed. It
never prints a key:

```
Slot              Provider    Model                        Key                                               Request  Time
primary writer    openrouter  anthropic/claude-sonnet-5.5  found in environment variable OPENROUTER_API_KEY  ok       0.84 s
secondary writer  google      gemini-3.8-flash             found in credentials.toml                         FAILED   0.31 s
scoring model     openrouter  anthropic/claude-haiku-5.5   found in environment variable OPENROUTER_API_KEY  ok       0.52 s

Problems:
  secondary writer: the key was refused (google: API key not valid).
    Check the key, or run 'shannon setup' to enter a new one.
1 of 3 models failed.
```

The failures it names: no key found, the key was refused, out of credit, unknown model, rate
limited, could not reach the provider, the provider is unavailable, the request was refused.
`shannon doctor --offline` only checks that each key is found.
