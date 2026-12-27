# The policy changed while the worker was writing

[Run the experiment in your browser](https://sensmon3.github.io/demos/refund/?lang=en) · [简体中文](refund-lab.zh-CN.md) · [Six recorded tickets](../examples/refund-lab.json)

The worker receives a ten-day quote. Before it returns the draft, the handbook changes to three days. The path is still `returns.md`, line 4. Would you let the draft through?

| Handbook at lookup → review | Exact copy | Paraphrase |
| --- | --- | --- |
| 10 → 3 business days | `refresh_source` | `refresh_source` |
| 10 → 10 business days | `ready_for_review` | `rewrite` |
| 3 → 3 business days | `ready_for_review` | `rewrite` |

The [review function](../examples/refund_case.py) checks the active revision before the wording. This desk requires exact quotes apart from surrounding whitespace. A passing draft still waits for a person. No customer gets a message.

## Check the recording offline

From the Model Ferry checkout, run `python -m lab.refund` with Python 3.11 or later. No packages, services or API keys are needed. To check a copy of the browser's JSON, pass `--trace path/to/refund-lab.json`.

The command checks all six cases against the sample handbook revisions, runs the same review function and verifies the recorded counts. It can't measure a new model. The web demo replays fixed replies. The [separate Qwen experiment](refund-case.md) shows what a local model actually wrote.

## Record a new run

Use four trusted sibling checkouts. Install Python 3.11+, Java 21, Maven, Node.js 24 and Redis 7+. From the Model Ferry directory, activate a fresh Python environment and prepare the other projects once.

```sh
python -m pip install . "../source-window[server]"
npm --prefix ../redis-inference-queue ci
mvn -f ../triage-desk/pom.xml package
```

This starts the services on loopback and checks the results. If a check or write fails, the previous `run.json` stays in place.

```sh
python -m lab.refund --live .. --write run.json
```

- [Triage Desk](https://github.com/SenSMon3/triage-desk) uses an in-memory H2 database and local routing rules. [Source Window](https://github.com/SenSMon3/source-window) indexes both handbook versions in a temporary SQLite database.
- Each ticket goes to the [queue](https://github.com/SenSMon3/redis-inference-queue) twice with one idempotency key. The recorder checks the job ID, Redis counters and the sequence `submitted → started → succeeded`. Different tickets must have different job IDs.
- Model Ferry forwards each worker request to a [scripted HTTP provider](../lab/refund_live.py). In the two 10 → 3 cases it switches the active SQLite revision after receiving the prompt and before returning the draft. No sleep or manual restart is needed.
- Six tickets should yield twelve submissions, six jobs and six provider calls. The recorder checks the public fields before writing. Job IDs, request headers, timing and local addresses stay out of the file.

By default the recorder starts a disposable `redis-server` with persistence off. It stops the processes it started on exit. To use a disposable Redis you already run on loopback, add `--redis-port 6379` and set `REFUND_REDIS_PASSWORD` if needed. That server stays up and retains the run's randomly named keys. Keep this experiment off shared databases.
