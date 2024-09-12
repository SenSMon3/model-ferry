import httpx

from model_ferry.state import RouteState
from test_chat import BODY, PATH, PRIMARY, gateway

ROUTE = PRIMARY.model_copy(update={"failure_limit": 1, "cooldown_s": 30})


def test_only_one_probe_after_cooldown_and_old_success_cannot_reset_it(monkeypatch):
    now = 100
    monkeypatch.setattr("model_ferry.state.time", type("Clock", (), {"monotonic": lambda: now}))
    state = RouteState(ROUTE)
    late = state.enter()
    state.leave(state.enter(), False)
    assert state.circuit() == "open"
    assert state.enter() is None
    now += 30
    probe = state.enter()
    assert probe.probe
    state.leave(late, True)
    assert state.circuit() == "half_open"
    assert state.enter() is None
    state.leave(probe, False)
    assert state.circuit() == "open"
    now += 30
    state.leave(state.enter(), None)  # Cancelled probe frees its position.
    state.leave(state.enter(), True)
    assert state.circuit() == "closed"
    assert state.failures == state.inflight == 0


def test_open_circuit_does_not_contact_provider_and_supplies_wait_time():
    with gateway(lambda _: httpx.Response(503), ROUTE) as client:
        assert client.post(PATH, json=BODY).status_code == 502
        retry = client.post(PATH, json=BODY)
        assert retry.status_code == 503
        assert retry.json()["error"]["code"] == "circuit_open"
        assert 1 <= int(retry.headers["retry-after"]) <= 30
        state = client.get("/status").json()["routes"][0]
        assert state["admitted"] == state["skipped"] == 1


def test_bad_request_does_not_trip_a_provider():
    with gateway(lambda _: httpx.Response(400), ROUTE) as client:
        assert client.post(PATH, json=BODY).status_code == 400
        assert client.get("/status").json()["routes"][0]["circuit"] == "closed"
