"""Keep browser evidence, service responses and the review rule in agreement."""

import asyncio
import json
import subprocess
import sys
from types import SimpleNamespace

import httpx
import pytest

from lab import refund, refund_live


def recording():
    return json.loads(refund.RECORDING.read_text(encoding="utf-8"))


def test_replay_uses_only_the_python_standard_library():
    replay = subprocess.run(
        [sys.executable, "-E", "-S", "-m", "lab.refund"],
        cwd=refund.RECORDING.parents[1],
        check=True,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert "6 tickets, 12 submissions, 6 jobs, 6 provider calls" in replay.stdout
    for name, case in refund.SCENARIOS.items():
        line = next(row for row in replay.stdout.splitlines() if row.split()[0] == name)
        assert line.split()[-1] == case.expected


@pytest.mark.parametrize(
    "change",
    [
        {"source_check": "unchanged"},
        {"active": refund.citation("ten")},
        {"source": {**refund.citation("ten"), "start": 5}},
        {"draft": "Unrelated customer data"},
        {"decision": "ready_for_review"},
        {"provider_calls": 2},
        {"jobs": True},
        {"submissions": 1},
        {"job": "unexpected internal ID"},
    ],
)
def test_evidence_and_public_fields_are_pinned(change):
    data = recording()
    data["cases"][0].update(change)
    with pytest.raises(ValueError, match="stale"):
        refund.verify(data)


@pytest.mark.parametrize("row", [None, [], "not a case", 42])
def test_malformed_case_fails_without_printing_the_payload(row):
    data = recording()
    data["cases"][0] = row
    with pytest.raises(ValueError, match="^stale: unexpected or missing fields$"):
        refund.verify(data)


def test_offline_validator_exercises_the_same_gate_as_the_live_ticket(monkeypatch):
    monkeypatch.setattr(refund, "review", lambda *args: (True, "ready_for_review"))
    with pytest.raises(ValueError, match="review gate"):
        refund.verify(recording())


def test_unexpected_live_metadata_cannot_replace_the_last_good_trace(tmp_path, monkeypatch, capsys):
    output = tmp_path / "trace.json"
    output.write_bytes(b"previous")

    async def contaminated(root, redis_port):
        data = recording()
        data["cases"][1]["source"]["account"] = "do-not-publish"
        return data

    monkeypatch.setattr(refund_live, "capture", contaminated)
    monkeypatch.setattr(sys, "argv", ["lab.refund", "--live", ".", "--write", str(output)])
    with pytest.raises(SystemExit) as error:
        refund.main()
    assert error.value.code == 2
    assert output.read_bytes() == b"previous"
    assert "do-not-publish" not in capsys.readouterr().err


def test_recording_replaces_the_previous_file_only_after_a_complete_write(tmp_path, monkeypatch):
    target = tmp_path / "trace.json"
    target.write_bytes(b"previous")

    def no_space(_):
        assert target.read_bytes() == b"previous"
        raise OSError("disk full")

    with monkeypatch.context() as patch:
        patch.setattr(refund.os, "fsync", no_space)
        with pytest.raises(OSError, match="disk full"):
            refund.save_recording(target, recording())
    assert target.read_bytes() == b"previous"
    assert list(tmp_path.iterdir()) == [target]

    refund.save_recording(target, recording())
    assert target.read_bytes() == refund.RECORDING.read_bytes()
    assert list(tmp_path.iterdir()) == [target]


def test_revision_switch_waits_for_a_worker_request_with_the_old_quote():
    changes = []
    app = refund_live.scripted_provider(SimpleNamespace(checkout=changes.append))
    path = "/v1/chat/completions"

    async def exercise():
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://local") as client:
            assert (await client.post(path, json={})).status_code == 409
            app.state.case = refund.SCENARIOS["both"]
            app.state.calls = 0
            message = {"role": "user", "content": "unexpected input"}
            body = {"model": "refund-fixture", "messages": [message]}
            assert (await client.post(path, json=body)).status_code == 422
            assert not changes
            message["content"] = "Copy this.\n" + refund.citation("ten")["quote"]
            reply = (await client.post(path, json=body)).raise_for_status().json()
            assert reply["choices"][0]["message"]["content"] == refund.response(app.state.case)
            assert changes == [refund.REVISIONS["three"]]

    asyncio.run(exercise())


@pytest.mark.parametrize("second", [(1, "b", {}), (2, "a", {})])
def test_retries_share_one_job_but_tickets_cannot_share_a_job(second, monkeypatch):
    results = iter([(1, "a", {}), second])
    monkeypatch.setattr(refund_live, "collect", lambda services: next(results))
    script = SimpleNamespace(state=SimpleNamespace())
    db = SimpleNamespace(checkout=lambda revision: None)
    with pytest.raises(RuntimeError, match="shared a ticket or job"):
        asyncio.run(refund_live.record(None, db, script))
    assert script.state.case is None
