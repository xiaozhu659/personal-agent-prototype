"""Pure-offline verification for the v48 per-event progress guard."""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict
import json
from pathlib import Path
import sys
from typing import Any


HERE = Path(__file__).resolve().parent
RELATIONSHIP = HERE.parent
for directory in (
    HERE,
    RELATIONSHIP / "v33",
    RELATIONSHIP / "v34",
):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from contracts import (  # noqa: E402
    BasisCitation,
    DecisionDraft,
    DecisionProviderSnapshot,
    RuleTerms,
)
from bounded_life import run_bounded_life_simulation  # noqa: E402
from life_cases import build_life_cases  # noqa: E402
from offline_provider import OfflineDecisionProvider  # noqa: E402
from progress_guard import ProgressPolicy  # noqa: E402


REPORT_SCHEMA = "relationship-fitting-room-v48-offline-progress-verification-v1"
ARTIFACTS = HERE / "artifacts"
REPORT_PATH = ARTIFACTS / "offline-progress-verification-v1.json"


def _draft(
    event: Any,
    *,
    actor_id: str,
    action: str,
    start: int | None,
    end: int | None,
    reply_to: str | None,
    reason_code: str,
) -> DecisionDraft:
    state = event.states[actor_id]
    fact = state.facts[0]
    return DecisionDraft(
        actor_id=actor_id,
        action=action,
        topic=event.scenario.topic,
        reply_to=reply_to,
        terms=RuleTerms(
            topic=event.scenario.topic,
            resource=event.scenario.resource,
            start_minute=start,
            end_minute=end,
            effects=event.scenario.requested_effects,
            conditions=("播放时保持安静音量，不打扰闻舟阅读",),
            scope="simulation_only",
        ),
        reason_code=reason_code,
        trial_ready=action in {"propose", "counterpropose"},
        basis=(
            BasisCitation(
                source_kind="own",
                source_id=fact.fact_id,
                epistemic_status=fact.epistemic_status,
                statement=fact.text,
            ),
        ),
        public_summary=f"{state.display_name}对模拟试行时段提出公开方案。",
    )


class _ReplayThenOffline:
    """Replay the three v47 public offers, then continue by offline policy."""

    provider_id = "v48-v47-prefix-replay-then-offline-policy"
    model_id = "recorded-prefix-plus-offline-policy"

    def __init__(self, prefix: list[DecisionDraft]) -> None:
        self._prefix = prefix
        self._offline = OfflineDecisionProvider()
        self._replayed = 0

    def snapshot(self) -> DecisionProviderSnapshot:
        delegated = self._offline.snapshot()
        return DecisionProviderSnapshot(
            provider_id=self.provider_id,
            model_id=self.model_id,
            decision_calls=self._replayed + delegated.decision_calls,
            external_model_calls=0,
            extra={
                "replayed_public_prefix_calls": self._replayed,
                "delegated_offline_policy_calls": delegated.decision_calls,
            },
        )

    def decide(self, context: Any) -> DecisionDraft:
        if self._replayed < len(self._prefix):
            draft = self._prefix[self._replayed]
            if draft.actor_id != context.actor_id:
                raise AssertionError("recorded public prefix actor mismatch")
            self._replayed += 1
            return draft
        return self._offline.decide(context)


def run_offline_verification() -> dict[str, Any]:
    case = next(
        item for item in build_life_cases()
        if item.case_id == "V34LIFE-A"
    )
    event = case.events[0]
    prefix = [
        _draft(
            event,
            actor_id="synthetic-linqiao",
            action="propose",
            start=22 * 60,
            end=22 * 60 + 40,
            reply_to=None,
            reason_code="PROPOSE_TRIAL_AUDIO_SLOT",
        ),
        _draft(
            event,
            actor_id="synthetic-wenzhou",
            action="counterpropose",
            start=21 * 60 + 30,
            end=22 * 60 + 10,
            reply_to="D-0001",
            reason_code="COUNTERPROPOSE_EARLIER_QUIET_SLOT",
        ),
        _draft(
            event,
            actor_id="synthetic-linqiao",
            action="counterpropose",
            start=21 * 60 + 45,
            end=22 * 60 + 25,
            reply_to="D-0002",
            reason_code="COUNTERPROPOSE_MIDPOINT_QUIET_SLOT",
        ),
    ]
    provider = _ReplayThenOffline(prefix)
    outcome = run_bounded_life_simulation(
        case,
        provider=provider,
        max_decisions=8,
    )
    report = outcome.to_public_dict()
    negotiations = []
    for item in report["negotiations"]:
        action_counts = Counter(
            decision["action"] for decision in item["decisions"]
        )
        negotiations.append({
            "event_id": item["event_id"],
            "decision_count": item["decision_count"],
            "actions": dict(sorted(action_counts.items())),
            "stop_reason": item["stop_reason"],
            "guard_rule": item.get("stop_detail", {}).get("rule"),
            "attempted_not_appended": item.get("stop_detail", {}).get(
                "attempted_not_appended",
                False,
            ),
        })
    first = negotiations[0]
    if (
        first["event_id"] != "V34A01"
        or first["decision_count"] != 2
        or first["stop_reason"] != "stalled_no_progress"
        or first["guard_rule"]
        != "mutual_acceptability_reached_requires_explicit_response"
        or not first["attempted_not_appended"]
    ):
        raise RuntimeError("v48 offline replay did not stop at the expected point")
    if (
        report["counts"]["no_progress_stops"] < 1
        or report["counts"]["events_negotiated"] < 2
    ):
        raise RuntimeError("later life events did not continue after the guard")
    return {
        "schema": REPORT_SCHEMA,
        "real_model_output": False,
        "external_model_calls": 0,
        "api_key_access": False,
        "network_access": False,
        "source_case_id": case.case_id,
        "replayed_public_prefix": {
            "source": "v47 first three public actions, re-expressed as offline drafts",
            "committed_decisions_after_guard": 2,
            "rejected_attempt_not_appended": True,
        },
        "policy": asdict(ProgressPolicy()),
        "counts": report["counts"],
        "negotiations": negotiations,
        "guard_stop_entries": [
            {
                "entry_id": item["entry_id"],
                "title": item["title"],
                "labels": item["labels"],
                "rule": item["detail"].get("rule"),
            }
            for item in report["timeline"]
            if item["kind"] == "negotiation_stopped_no_progress"
        ],
        "boundary": (
            "Offline replay and deterministic policy only; no real model call, "
            "no real profile and no proof of natural-language quality."
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    arguments = parser.parse_args()
    report = run_offline_verification()
    encoded = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if arguments.write:
        ARTIFACTS.mkdir(parents=True, exist_ok=True)
        REPORT_PATH.write_text(encoded, encoding="utf-8")
    print(encoded, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
