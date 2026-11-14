# Reproduce a routing decision

Use a Python 3.11+ virtual environment. The replay starts the gateway and two
loopback providers. It needs no model account.

~~~sh
python -m pip install ".[dev]"
python -m pytest -q tests/test_loopback.py tests/test_circuit.py
python -m lab.replay
python -m pytest -q
~~~

When changing failover, show the last event the client received and whether a
second provider saw the prompt. A role-only event and the first piece of text
have different consequences. Add a case on each side of that boundary.

For a stuck stream, include the route state before the request and after the
upstream closes. Replace prompts and tokens with fixtures. The [operations
guide](docs/operations.md) lists the timers and circuit states.

The replay prints local measurements. Update [the recording](docs/traces.js)
only when the scenario changes. Keep unrelated timing changes out of the diff.
