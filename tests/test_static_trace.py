import json
from pathlib import Path

from lab.provider import SCENARIOS
from lab.replay import verify


def test_public_replay_matches_the_experiment_contract():
    data = Path("docs/traces.js").read_text(encoding="utf-8").strip()
    prefix = "window.FERRY_TRACES = "
    assert data.startswith(prefix) and data.endswith(";")
    recordings = json.loads(data[len(prefix) : -1])
    assert [trace["id"] for trace in recordings] == list(SCENARIOS)
    for trace in recordings:
        verify(trace)
