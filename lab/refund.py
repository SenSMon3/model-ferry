"""Check the public refund recording offline, or run all four services locally."""

import argparse
import asyncio
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import NamedTuple

from examples.refund_case import QUESTION, review

RECORDING = Path(__file__).resolve().parents[1] / "examples" / "refund-lab.json"
# Source Window hashes the entire example handbook, including files outside returns.md.
REVISIONS = {"ten": "5d716277366339b59120", "three": "0658c7dcaceba64d3e77"}


class Scenario(NamedTuple):
    days: str
    update: bool
    paraphrase: bool
    expected: str


SCENARIOS = {
    "stale": Scenario("ten", True, False, "refresh_source"),
    "paraphrase": Scenario("three", False, True, "rewrite"),
    "verbatim": Scenario("three", False, False, "ready_for_review"),
    "both": Scenario("ten", True, True, "refresh_source"),
    "steady_ten": Scenario("ten", False, False, "ready_for_review"),
    "paraphrase_ten": Scenario("ten", False, True, "rewrite"),
}


def citation(days: str) -> dict:
    return {
        "revision": REVISIONS[days],
        "path": "returns.md",
        "start": 4,
        "end": 4,
        "quote": f"Refunds reach the original payment method within {days} business days.",
    }


def response(case: Scenario) -> str:
    if case.paraphrase:
        return f"The refund will reach your original payment method in {case.days} business days."
    return citation(case.days)["quote"]


def verify(report: dict) -> None:
    """Only allow public fixture fields. Never print unexpected values from a run."""
    if not isinstance(report, dict) or set(report) != {"schema", "provider", "question", "cases"}:
        raise ValueError("Unexpected fields in the recording")
    if (
        type(report["schema"]) is not int
        or report["schema"] != 1
        or report["provider"] != "scripted"
        or report["question"] != QUESTION
    ):
        raise ValueError("Unknown recording or provider")
    rows = report["cases"]
    if not isinstance(rows, list) or len(rows) != len(SCENARIOS):
        raise ValueError("Expected six cases")

    for row, (name, case) in zip(rows, SCENARIOS.items(), strict=True):
        required = {
            "id": name,
            "source": citation(case.days),
            "active": citation("three" if case.update else case.days),
            "route_status": "SUGGESTED",
            "source_check": "changed" if case.update else "unchanged",
            "draft": response(case),
            "submissions": 2,
            "jobs": 1,
            "provider_calls": 1,
            "verbatim": not case.paraphrase,
            "decision": case.expected,
        }
        if not isinstance(row, dict) or set(required) != set(row):
            raise ValueError(f"{name}: unexpected or missing fields")
        for key, expected in required.items():
            # JSON distinguishes booleans from integer counts. Python's True == 1 does not.
            if json.dumps(row[key], sort_keys=True) != json.dumps(expected, sort_keys=True):
                raise ValueError(f"{name}: unexpected {key}")

        current = {"status": row["source_check"], "target": row["active"]["revision"]}
        actual = review(row["source"], current, row["draft"])
        if actual != (row["verbatim"], row["decision"]):
            raise ValueError(f"{name}: review gate disagrees with the recording")


def save_recording(path: Path, report: dict) -> None:
    """Leave the last successful recording intact if the new write fails."""
    verify(report)
    temp = None
    try:
        with NamedTemporaryFile(
            dir=path.parent, prefix=".refund-", suffix=".tmp", delete=False
        ) as pending:
            temp = Path(pending.name)
            pending.write((json.dumps(report, indent=2) + "\n").encode("utf-8"))
            pending.flush()
            os.fsync(pending.fileno())
        temp.replace(path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--trace", type=Path, default=RECORDING, help="Check a saved JSON file")
    modes.add_argument("--live", type=Path, help="Parent of the four trusted project checkouts")
    parser.add_argument("--write", type=Path, help="Save the verified live recording as JSON")
    parser.add_argument("--redis-port", type=int, help="Use an existing disposable loopback Redis")
    args = parser.parse_args()
    if not args.live and (args.write or args.redis_port is not None):
        parser.error("--write and --redis-port require --live")
    if args.redis_port is not None and not 1 <= args.redis_port <= 65535:
        parser.error("Invalid local Redis port")
    try:
        if args.live:
            from .refund_live import capture

            report = asyncio.run(capture(args.live.resolve(), args.redis_port))
        else:
            report = json.loads(args.trace.read_text(encoding="utf-8"))
        if args.write:
            save_recording(args.write, report)
        else:
            verify(report)
    except (ImportError, OSError, ValueError, RuntimeError) as exc:
        parser.error(str(exc))
    print("Live services, scripted replies" if args.live else "Offline replay, scripted replies")
    rows = report["cases"]
    for row in rows:
        print(f"{row['id']:16}  {row['source_check']:10}  {row['decision']}")
    totals = {
        key: sum(row[key] for row in rows) for key in ("submissions", "jobs", "provider_calls")
    }
    print(
        f"{len(rows)} tickets, {totals['submissions']} submissions, {totals['jobs']} jobs, "
        f"{totals['provider_calls']} provider calls. Nothing sent to a customer."
    )


if __name__ == "__main__":
    main()
