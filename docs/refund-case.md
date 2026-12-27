# Two successful model calls and no usable reply

[简体中文](refund-case.zh-CN.md) · [Recorded inputs and outputs](../examples/refund-trace.json) · [Example code](../examples/refund_case.py)

I ran the same refund question through four local services twice. Both jobs finished. Neither draft passed the checks in the example.

## Two successful calls, two withheld drafts

The question was *How long do refunds take to reach the original payment method?* I used two fictional tickets and `qwen2.5:0.5b` on Ollama.

| Ticket | Draft | Handbook at review time | Decision |
| --- | --- | --- | --- |
| 1 | ten business days | three business days | `refresh_source` |
| 2 | three business days | three business days | `rewrite` |

I paused the worker after the first job entered Redis. While it waited, I replaced the ten-day policy with the three-day policy. The file path and line number stayed the same. The quote changed.

The second answer looks right in the table. Here are the actual sentences.

> **Handbook** — Refunds reach the original payment method within three business days.
>
> **Draft** — Refunds for transactions with the original payment method reach within three business days.

The example requires a verbatim quote. It checks the revision first, so a policy change takes precedence over a wording mismatch. A paraphrase can be acceptable in another application. The gateway only sees a successful request in both cases.

## Replay it without a model

With Python 3.11+ in a fresh virtual environment, run these commands from the Model Ferry checkout.

```sh
python -m pip install ".[dev]"
python -m pytest -q tests/test_refund_trace.py
```

The [two tests](../tests/test_refund_trace.py) feed the saved service responses back through the example. They check that each ticket reused one job ID and produced the recorded decision. They make no network requests. A live model may produce different text.

## Where each decision happens

[The desk](https://github.com/SenSMon3/triage-desk) opens a ticket and suggests a route using local rules. [Source Window](https://github.com/SenSMon3/source-window) finds the original sentence with SQLite FTS5. The script submits the same job twice to the [Redis queue](https://github.com/SenSMon3/redis-inference-queue) with one idempotency key. A worker requests a draft through [Model Ferry](../README.md). Finally the script checks the quote against the active handbook and leaves the ticket open. It never sends email.

The recording has two clocks. `events` starts at the beginning of the example and `queue` starts at the first submission.

## Start the services

Use a disposable local Redis database and the bundled handbook. The commands below use separate terminals, each in the corresponding checkout with its dependencies installed. The local model needs to support Chat Completions. JSON Schema support is optional.

1. Start Model Ferry on port 8311 with a `local-chat` route. For Ollama, edit the model name in [examples/ollama.toml](../examples/ollama.toml) and run `python -m model_ferry --config examples/ollama.toml`.
2. In [Redis inference queue](https://github.com/SenSMon3/redis-inference-queue), run `npm ci`. Set `REDIS_URL` and a fresh `QUEUE_NAMESPACE` for both processes. Start `npm start` and `npm run worker`. The API listens on 8312. The worker defaults to Model Ferry.
3. In [Triage Desk](https://github.com/SenSMon3/triage-desk), run `mvn package`. Start `java -jar target/triage-desk.jar --spring.datasource.url=jdbc:h2:mem:refund` on port 8313. For model suggestions set `TRIAGE_MODEL_BASE_URL=http://127.0.0.1:8311/v1` and `TRIAGE_MODEL_NAME=local-chat`. Otherwise the desk uses local rules.
4. In [Source Window](https://github.com/SenSMon3/source-window), run `python -m pip install ".[server]"`, then `source-window index examples/v1`. Start `python -m uvicorn source_window.api:factory --factory --host 127.0.0.1 --port 8314`. The built-in lexical picker is enough for this example.

## Try a stale response

Pause the queue worker by stopping just that process. From the Model Ferry directory run

```sh
python examples/refund_case.py --create-ticket
```

Wait until the job is queued. In the Source Window directory run `source-window index examples/v2` against the same database. Restart the worker within 90 seconds. The output should say `refresh_source`. Run the example again with the worker running normally.

| Decision | What happened |
| --- | --- |
| `refresh_source` | The quote or the active revision changed while the job was running. |
| `rewrite` | The draft failed an exact copy check. The script withholds it. |
| `ready_for_review` | Both checks passed. A reviewer still decides the ticket route. |

Open the [local inbox](http://127.0.0.1:8313/) to inspect the routing suggestion. Each run creates a new ticket. Only the second submission inside the same run reuses the first job.
