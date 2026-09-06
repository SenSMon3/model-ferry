# Model Ferry

A Python gateway for OpenAI-compatible Chat Completions. Give two providers the same model alias and point your client at one URL.

[简体中文](README.zh-CN.md) · [Replay the requests](https://sensmon3.github.io/model-ferry/) · [Configuration](docs/operations.md)

## When can a stream switch providers?

I gave two mock servers different answers to “Which pier is open?” The primary says 04 and the backup says 07. All four requests returned HTTP 200 to the client.

| What happened on the primary | What the client read |
| --- | --- |
| Normal response | `Pier 04 is open.` |
| Role and heartbeats, no output within 250 ms | `Pier 07 is open.` from the backup |
| The stream broke after one word | `Pier` followed by `truncated_stream` |
| Invalid JSON before any output | `Pier 07 is open.` from the backup |

The [stream reader](model_ferry/stream.py) buffers role-only events. Text, tool arguments or a finish reason commit the gateway to that provider. If it disconnects after that, the client gets an error. The client never gets a mix of the two replies.

<p align="center">
  <a href="https://sensmon3.github.io/model-ferry/"><img src="docs/ferry.svg" width="504" alt="The primary times out before the first token. The backup sends the full answer."></a>
</p>

## Run the four cases

Use Python 3.11+ in a virtual environment at the repository root.

```sh
python -m pip install ".[dev]"
python -m lab.replay
python -m pytest -q
```

[The script](lab/replay.py) starts the gateway and two mock providers on loopback. Replies and token counts are fixtures. The timings come from local HTTP requests. To refresh the [recording](docs/traces.js), run `python -m lab.replay --write docs/traces.js` and open `docs/index.html`.

## A run with a local model

A draft can quote the handbook exactly and still be wrong. [Change the policy while a ticket waits](docs/refund-case.md) and inspect the review decision.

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

## License

[PolyForm Noncommercial 1.0.0](LICENSE.md) applies to the original code. Commercial use outside its terms requires separate permission. See [NOTICE](NOTICE) for scope and attribution.
