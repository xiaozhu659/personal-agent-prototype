"""Pure-offline v46 rehearsal for bounded life and truthful failure reporting."""

from __future__ import annotations

from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path
import sys
from typing import Any, Iterator


HERE = Path(__file__).resolve().parent
V45 = HERE.parent / "v45"
if str(V45) not in sys.path:
    sys.path.insert(0, str(V45))

import run_v45 as base  # noqa: E402
from fake_transport import FakeTransportError, FixtureHttpTransport  # noqa: E402

import bounded_life  # noqa: E402


REHEARSAL_SCHEMA = "relationship-fitting-room-v46-bounded-rehearsal-v1"
FAILURE_SCHEMA = "relationship-fitting-room-v46-failure-reporting-v1"


@contextmanager
def _bounded_life(max_decisions: int) -> Iterator[None]:
    original = base.run_life_simulation

    def run(case: Any, *, provider: Any) -> Any:
        return bounded_life.run_bounded_life_simulation(
            case,
            provider=provider,
            max_decisions=max_decisions,
        )

    base.run_life_simulation = run
    try:
        yield
    finally:
        base.run_life_simulation = original


def _public_attempts(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            key: deepcopy(item.get(key))
            for key in (
                "case_id",
                "actor_id",
                "round_index",
                "stage",
                "review_accepted",
                "result_code",
                "action",
                "verdict",
                "frame_digest",
                "candidate_digest",
                "generation_calls_delta",
                "review_calls_delta",
                "external_model_calls_delta",
                "generated_raw_digest",
                "reviewed_raw_digest",
            )
        }
        for item in items
    ]


@contextmanager
def _observe_decision_attempts() -> Iterator[list[dict[str, Any]]]:
    observed: list[dict[str, Any]] = []
    original = base.ControlledDecisionProvider

    class ObservedControlled(original):  # type: ignore[misc, valid-type]
        def decide(self, context: Any) -> Any:
            before = len(self.public_attempts)
            try:
                return super().decide(context)
            finally:
                current = self.public_attempts
                if len(current) > before:
                    observed.extend(_public_attempts(current[before:]))

    base.ControlledDecisionProvider = ObservedControlled
    try:
        yield observed
    finally:
        base.ControlledDecisionProvider = original


class _FailOnCall:
    def __init__(self, inner: Any, *, fail_on: int) -> None:
        self._inner = inner
        self._fail_on = fail_on
        self.calls = 0

    def post(self, *args: Any, **kwargs: Any) -> bytes:
        self.calls += 1
        if self.calls == self._fail_on:
            raise FakeTransportError(
                "v46 纯离线故障注入：第二次生成运输失败",
                code="V46_INJECTED_SECOND_CALL_FAILED",
            )
        return self._inner.post(*args, **kwargs)


def run_bounded_rehearsal(
    root: Path,
    *,
    cipher: Any,
    max_decisions: int = 3,
) -> dict[str, Any]:
    execution = root / "bounded"
    with _bounded_life(max_decisions):
        result = base.run_injected_rehearsal(execution, cipher=cipher)
    report = result.report
    case = result.case
    if report["status"] != "archived" or case is None:
        raise RuntimeError("v46 有界演练没有形成可校验案例")
    counts = deepcopy(case["outcomes"]["source_counts"])
    stop_entries = [
        entry for entry in case["timeline"]
        if entry["source_kind"] == "simulation_stopped_case_decision_budget"
    ]
    cap_hit = counts.get("budget_stopped") == 1
    if (cap_hit and len(stop_entries) != 1) or (
        not cap_hit and stop_entries
    ):
        raise RuntimeError("v46 有界演练预算停止记录与计数不一致")
    return {
        "schema": REHEARSAL_SCHEMA,
        "status": report["status"],
        "transport_mode": report["transport_mode"],
        "real_model_output": False,
        "external_model_calls_reported": report[
            "underlying_external_model_calls"
        ],
        "max_decisions": max_decisions,
        "accepted_decisions": report["accepted_decisions"],
        "accepted_expressions": report["accepted_expressions"],
        "decision_cap_hit": cap_hit,
        "completed_planned_period": case["completion"][
            "completed_planned_period"
        ],
        "stop_entry_id": (
            stop_entries[0]["entry_id"] if stop_entries else None
        ),
        "stop_kind": (
            stop_entries[0]["source_kind"] if stop_entries else None
        ),
        "source_counts": counts,
        "case_artifact_sha256": case["artifact_sha256"],
    }


def run_failure_reporting_rehearsal(
    root: Path,
    *,
    cipher: Any,
) -> dict[str, Any]:
    generator = _FailOnCall(
        FixtureHttpTransport("decision_generation"),
        fail_on=2,
    )
    transports = (
        generator,
        FixtureHttpTransport("decision_review"),
        FixtureHttpTransport("expression_generation"),
        FixtureHttpTransport("expression_review"),
    )
    freeze = base.build_freeze()
    with _observe_decision_attempts() as observed:
        result = base.execute_gated(
            root / "failure",
            authorization=base.adapters.AUTHORIZATION,
            credential_loader=lambda: (
                "sk-v46-injected-fixture-only-000000000000"
            ),
            transports=transports,
            freeze_record=freeze,
            ledger_paths=tuple(
                root / f"failure-ledger-{index}.json"
                for index in range(1, 5)
            ),  # type: ignore[arg-type]
            database_path=root / "failure.sqlite3",
            cipher=cipher,
        )
    report = result.report
    model_review_accepted = sum(
        item["review_accepted"] is True for item in observed
    )
    return {
        "schema": FAILURE_SCHEMA,
        "status": report["status"],
        "fatal_code": report["fatal_code"],
        "transport_mode": report["transport_mode"],
        "real_model_output": False,
        "external_model_calls_reported": report[
            "underlying_external_model_calls"
        ],
        "decision_port_attempts": len(observed),
        "decision_model_review_accepted": model_review_accepted,
        "host_committed_decisions": None,
        "reported_by_legacy_initialisers": {
            "decision_attempts": report["decision_attempts"],
            "accepted_decisions": report["accepted_decisions"],
        },
        "attempts": observed,
        "archive_is_null": result.case is None,
    }


__all__ = [
    "FAILURE_SCHEMA",
    "REHEARSAL_SCHEMA",
    "run_bounded_rehearsal",
    "run_failure_reporting_rehearsal",
]
