import pytest
from fastapi.testclient import TestClient

from lab.provider import PATH, provider


@pytest.mark.parametrize(
    "name,scenario,done",
    [
        ("primary", "broken", False),
        ("primary", "invalid", False),
        ("primary", "steady", True),
        ("backup", "broken", True),
    ],
)
def test_faults_are_confined_to_primary(name, scenario, done):
    seen = []

    def record(lane, kind, detail):
        seen.append((lane, kind))

    with TestClient(provider(name, scenario, record)) as client:
        response = client.post(PATH, json={"model": name, "stream": True})
        assert (b"[DONE]" in response.content) == done
    assert seen[0] == (name, "open")
    assert seen[-1][1] == ("finish" if done else "eof" if scenario == "broken" else "bad")
