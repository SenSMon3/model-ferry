# Model Ferry

Model Ferry is a Python gateway for OpenAI-compatible Chat Completions. Set your client's model to `local-chat` and list the providers for that alias in [a TOML file](examples/routes.toml). The gateway tries them in order.

[简体中文](README.zh-CN.md) · [Routing demo](https://sensmon3.github.io/model-ferry/) · [Configuration and timeouts](docs/operations.md)

[Change the refund policy while a reply is in flight.](https://sensmon3.github.io/demos/refund/?lang=en) The draft can quote the handbook word for word and still need a second look. [Replay six tickets locally](docs/refund-lab.md) with `python -m lab.refund`.

<p align="center">
  <a href="https://sensmon3.github.io/model-ferry/"><img src="docs/ferry.svg" width="504" alt="The primary times out before the first token. The backup sends the full answer."></a>
</p>

## Run it with Ollama

Start Ollama and set `model` in [examples/ollama.toml](examples/ollama.toml) to a tag you have installed. From the repository root, in a Python 3.11+ virtual environment, install the gateway with `python -m pip install .` and start it.

```sh
python -m model_ferry --config examples/ollama.toml
```

In a second terminal, try a regular request and a stream.

```sh
python examples/chat.py
python examples/chat.py --stream "Explain a circuit breaker in two sentences."
```

For an existing SDK, set the base URL to `http://127.0.0.1:8311/v1` and the model to `local-chat`. Use a placeholder if the SDK insists on an API key. The gateway doesn't authenticate clients. Keep it on loopback.

Without a config file, `python -m model_ferry` reads `FERRY_BASE_URL` and `FERRY_MODEL`. The defaults are `http://127.0.0.1:11434/v1` and `qwen3:8b`.

## Streaming failover

Give two routes the same alias to enable failover. Both endpoints may receive the prompt, even if the first one times out. Only use providers you trust with that data.

The [stream reader](model_ferry/stream.py) holds back role-only events. Once it sees text, a tool call, another nonempty output field or a finish reason, it sticks with that provider. A broken stream ends with an error instead of `[DONE]`. Check for that marker even on HTTP 200.

[Replay four requests](https://sensmon3.github.io/model-ferry/) to two mock servers. The primary answers “Which pier is open?” with 04, the backup with 07. All four responses have status 200.

| Primary | Client receives |
| --- | --- |
| Completes normally | `Pier 04 is open.` |
| Sends only role and heartbeat events for 250 ms | `Pier 07 is open.` |
| Disconnects after the first word | `Pier` followed by `truncated_stream` |
| Sends invalid JSON before any output | `Pier 07 is open.` |

You can reproduce the [recorded requests](docs/traces.js) locally without Ollama.

```sh
python -m pip install ".[dev]"
python -m lab.replay
python -m pytest -q
```

[lab/replay.py](lab/replay.py) starts the gateway and both mock servers on loopback. Replies and token counts are fixed. The script measures HTTP timings on your machine. To update the demo, run `python -m lab.replay --write docs/traces.js` and open `docs/index.html`.

## Inspect a request

Look up `X-Request-ID` in the logs for the timings of each attempt. `X-Ferry-Route` names the selected provider. Token counts come from the provider when available.

- `GET /health` checks the process.
- `GET /v1/models` lists aliases.
- `GET /status` shows concurrency and circuit state for this process.

The gateway passes tool and structured output settings to the upstream model. [examples/classify.py](examples/classify.py) requests JSON from a compatible model. The [Qwen refund example](docs/refund-case.md) shows the separate checks the application ran on two successful responses.

## License

[PolyForm Noncommercial 1.0.0](LICENSE.md) applies to the original code. Commercial use outside its terms requires separate permission. See [NOTICE](NOTICE) for scope and attribution.
