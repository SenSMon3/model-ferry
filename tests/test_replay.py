import asyncio

import pytest

from lab.provider import SCENARIOS
from lab.replay import run


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_synthetic_fault_matrix_over_real_sockets(scenario):
    report = asyncio.run(run(scenario))
    events = report["events"]
    assert [e["ms"] for e in events] == sorted(e["ms"] for e in events)
    if scenario == "slow":
        assert any(e["kind"] == "close" for e in events)
        headers = next(e for e in events if e["kind"] == "headers")
        assert headers["ms"] >= report["budgetMs"] - 5
    if scenario == "broken":
        assert events[-1]["detail"] == "truncated_stream"
        assert not any(e["kind"] == "done" for e in events)
