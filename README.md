# Model Ferry

Model Ferry routes Chat Completions to OpenAI-compatible servers. If a provider stalls before the first token, it tries the next one. Once the first output reaches the client, a dropped stream ends with an error.

<p align="center">
  <a href="https://sensmon3.github.io/model-ferry/"><img src="docs/ferry.svg" width="504" alt="The primary times out before the first token. The backup sends the full answer."></a>
</p>

[Replay all four requests](https://sensmon3.github.io/model-ferry/) · [Configure the gateway](docs/operations.md)

## Try it without a model

Use Python 3.11+ in a virtual environment from the repository root.

```sh
python -m pip install ".[dev]"
python -m lab.replay
python -m pytest -q
```

The experiment starts a gateway and two synthetic providers on temporary loopback ports. It checks a healthy stream, a late first token, a dropped connection and malformed JSON. Timings measure local HTTP traffic. The text and usage counts are fixtures. Run `python -m lab.replay --write docs/traces.js` to update the offline replay, then open `docs/index.html`.

## Connect a model

Set the model tag in [examples/ollama.toml](examples/ollama.toml) to one installed on your machine. Start Ollama and run

```sh
python -m model_ferry --config examples/ollama.toml
```

In another terminal, try both delivery modes.

```sh
python examples/chat.py
python examples/chat.py --stream "Explain a circuit breaker in two sentences."
```

Point an existing Chat Completions client at `http://127.0.0.1:8311/v1` with model `local-chat`. A dummy key works if the SDK requires one. The server binds to loopback and has no client authentication. Keep it private.

Without a config file, `python -m model_ferry` reads `FERRY_BASE_URL` and `FERRY_MODEL`. Defaults are `http://127.0.0.1:11434/v1` and `qwen3:8b`. For failover, give [two trusted routes](examples/routes.toml) the same alias. Both may receive the prompt.

## Check a request

`GET /health` checks the process. `GET /v1/models` lists aliases. `GET /status` shows per-process concurrency and circuit state. Each upstream attempt writes a structured timing record keyed by `X-Request-ID`. Token counts appear only when the provider reports them.

The gateway forwards tool and structured-output options. The upstream determines which formats it supports. [Try JSON classification](examples/classify.py) with a compatible model.

For a full request path, [run a refund ticket through four local services](docs/refund-case.md). Pause the worker, change the policy, then resume it to see a stale answer get caught.
